"""Bowline, a small language that refuses to guess.

This package holds the interpreter, the terminal shell, the `bowline` command,
and a small API for running Bowline from Python:

    import bowline_language

    print(bowline_language.run('> "hello"'))

    print(bowline_language.run_file('bot.bow'))

A program with an @laptop block runs those lines on the laptop. Pass
laptop={'mode': 'inbox', 'folder': path} to send them through the Bowline app's
inbox instead of running them here.

A program that stops with a mistake raises bowline_language.BowlineError, which
carries the sentence Bowline printed and the line it happened on. Use
run_result() or run_file_result() when you would rather have the mistake back
as a value than as an exception.
"""

import os
import re

from . import bowline as _bowline

__version__ = "4.8.0"

__all__ = ['run', 'run_file', 'run_result', 'run_file_result',
           'Result', 'BowlineError', '__version__']

_LINE = re.compile(r'(?:^|\s)line (\d+): ')


class BowlineError(Exception):
    """A Bowline program stopped.

    .message is the sentence Bowline printed, and .line is the line it happened
    on, or None when the mistake was not on a line (a missing file, say).
    """

    def __init__(self, message, line=None):
        Exception.__init__(self, message)
        self.message = message
        self.line = line


class Result(object):
    """What a run left behind: whether it finished, what it printed, and why not."""

    def __init__(self, code, output, error, notes):
        self.code = code
        self.output = output
        self.error = error
        self.notes = notes

    @property
    def ok(self):
        return self.code == 0

    @property
    def line(self):
        return self.error.line if self.error is not None else None

    def __repr__(self):
        if self.ok:
            return '<Bowline finished, ' + str(len(self.output)) + ' characters out>'
        return '<Bowline stopped: ' + str(self.error) + '>'


class _Capture(object):
    """Where a program's output goes, instead of a terminal."""

    def __init__(self, confirm=None):
        self.out = []
        self.err = []
        self.confirm_fn = confirm

    def write(self, text):
        self.out.append(text)

    def write_err(self, text):
        self.err.append(text)

    def confirm(self, request):
        if self.confirm_fn is None:
            return None
        return bool(self.confirm_fn(request.get('action', ''), list(request.get('lines') or [])))

    def open_target(self, target, line, state):
        raise _bowline.BowlineError(line, 'There is nobody here to open "' + target + '". '
                                   'Write the file with @write and open it yourself.')


def _finish(capture, code):
    output = ''.join(capture.out)
    notes = ''.join(capture.err)
    if code == 0:
        return Result(0, output, None, notes)
    found = _LINE.search(notes)
    line = int(found.group(1)) if found else None
    return Result(code, output, BowlineError(notes.strip(), line), notes)


def run_result(source, folder=None, ask=False, confirm=None, laptop=None):
    """Run Bowline source text. Returns a Result; never raises for a mistake in it.

    folder  where its relative paths start (the current folder by default)
    ask     True to stop and ask before @run, @write and the rest
    confirm called as confirm(action, lines) and returns True to go ahead
    laptop  how @laptop blocks reach the laptop: {'mode': 'here'} runs them on
            this machine, {'mode': 'inbox', 'folder': path} sends them through
            the Bowline app's inbox. None means here.
    """
    if not isinstance(source, str):
        raise TypeError('run() takes the program as text, like: run(\'> "hello"\')')
    capture = _Capture(confirm)
    code = _bowline.run_source(source, {
        'io': capture,
        'ask': bool(ask),
        'base_dir': os.path.abspath(folder or os.getcwd()),
        'laptop': laptop
    })
    return _finish(capture, code)


def run(source, folder=None, ask=False, confirm=None, laptop=None):
    """Run Bowline source text and give back what it printed.

    Raises BowlineError if the program stops with a mistake.
    """
    result = run_result(source, folder=folder, ask=ask, confirm=confirm, laptop=laptop)
    if not result.ok:
        raise result.error
    return result.output


def run_file_result(path, folder=None, ask=False, confirm=None, laptop=None):
    """Run a .bow file. Returns a Result; never raises for a mistake in it."""
    path = os.fspath(path)
    capture = _Capture(confirm)
    code = _bowline.run_file(path, {
        'io': capture,
        'ask': bool(ask),
        'base_dir': os.path.abspath(folder or os.path.dirname(os.path.abspath(path)) or os.getcwd()),
        'laptop': laptop
    })
    return _finish(capture, code)


def run_file(path, folder=None, ask=False, confirm=None, laptop=None):
    """Run a .bow file and give back what it printed.

    Raises BowlineError if the program stops with a mistake.
    """
    result = run_file_result(path, folder=folder, ask=ask, confirm=confirm, laptop=laptop)
    if not result.ok:
        raise result.error
    return result.output
