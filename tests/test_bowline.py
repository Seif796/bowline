"""Tests for the Bowline interpreter.

Each test runs a small program the way a person would, with
`python3 -m bowline_language.cli`, and checks what comes back. The messages are
part of the language, so they are checked word for word.
"""

import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES = os.path.join(ROOT, 'bowline_language', 'examples')


def run_program(source, args=None, answer=None, workdir=None):
    """Write the program to a folder, run it, and give back the finished run."""
    workdir = workdir or tempfile.mkdtemp()
    path = os.path.join(workdir, 'program.bow')
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(source)
    env = dict(os.environ)
    env['PYTHONPATH'] = ROOT + os.pathsep + env.get('PYTHONPATH', '')
    return subprocess.run(
        [sys.executable, '-m', 'bowline_language.cli'] + list(args or []) + [path],
        cwd=workdir,
        env=env,
        input=answer if answer is not None else '',
        capture_output=True,
        text=True,
        timeout=120,
    )


class TheLanguage(unittest.TestCase):

    def test_a_first_program_prints_what_it_is_told_to(self):
        finished = run_program(
            '~ name : text = "Sofa"\n'
            '~ width : number = 4\n'
            '> "hello " + name\n'
            '> width * 2\n'
            '? width > 2 {\n'
            '  > "that is wide"\n'
            '}\n'
        )
        self.assertEqual(finished.returncode, 0)
        self.assertEqual(finished.stdout, 'hello Sofa\n8\nthat is wide\n')

    def test_a_wrong_type_stops_on_its_own_line(self):
        finished = run_program('~ age : number = 13\nage = "fourteen"\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(
            finished.stderr,
            'line 2: "age" is a number variable, but "fourteen" is text. '
            'Change the type to text, or drop the quotes.\n',
        )

    def test_a_third_is_refused_rather_than_rounded(self):
        finished = run_program('> 1 / 3\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(
            finished.stderr,
            "line 1: 1 / 3 doesn't come out exactly; it goes on forever. "
            "Bowline won't round it for you. Write the decimal you want, "
            'like 3.333.\n',
        )

    def test_dividing_by_zero_is_a_sentence_not_a_traceback(self):
        finished = run_program('> 1 / 0\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stderr, "line 1: You can't divide by zero.\n")

    def test_a_list_is_never_changed_in_place(self):
        finished = run_program(
            '~ a : list = list(1, 2)\n'
            '~ b : list = add(a, 3)\n'
            '> count(a)\n'
            '> count(b)\n'
        )
        self.assertEqual(finished.returncode, 0)
        self.assertEqual(finished.stdout, '2\n3\n')

    def test_json_is_the_text_form_of_a_value(self):
        finished = run_program(
            '~ p : map = map("name", "Sam")\n'
            '> tojson(p)\n'
            '~ back : map = fromjson("{\\"n\\": 2}")\n'
            '> at(back, "n")\n'
        )
        self.assertEqual(finished.returncode, 0)
        self.assertEqual(finished.stdout, '{"name": "Sam"}\n2\n')

    def test_a_file_cannot_change_its_own_questions(self):
        finished = run_program('@ask on\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(
            finished.stderr,
            "line 1: A file can't change its own questions. Only the person "
            'running it can, with --ask in the terminal, or :ask in the '
            'shell.\n',
        )


class TouchingTheComputer(unittest.TestCase):

    def test_it_writes_without_asking_by_default(self):
        folder = tempfile.mkdtemp()
        finished = run_program(
            '@write "written.txt" "hello"\n> "done"\n', workdir=folder
        )
        self.assertEqual(finished.returncode, 0)
        self.assertEqual(finished.stdout, 'done\n')
        with open(os.path.join(folder, 'written.txt'), encoding='utf-8') as f:
            self.assertEqual(f.read(), 'hello\n')

    def test_ask_stops_and_shows_what_it_is_about_to_do(self):
        folder = tempfile.mkdtemp()
        finished = run_program(
            '@write "written.txt" "hello"\n> "done"\n',
            args=['--ask'],
            answer='y\n',
            workdir=folder,
        )
        self.assertEqual(finished.returncode, 0)
        self.assertIn('asking is on, so I will stop before @run, @write',
                      finished.stderr)
        self.assertIn('Bowline wants to write this file', finished.stdout)
        self.assertIn('written.txt', finished.stdout)
        self.assertIn('Type y to do it, anything else to skip:', finished.stdout)
        with open(os.path.join(folder, 'written.txt'), encoding='utf-8') as f:
            self.assertEqual(f.read(), 'hello\n')

    def test_anything_but_y_skips_it(self):
        folder = tempfile.mkdtemp()
        finished = run_program(
            '@write "written.txt" "hello"\n> "done"\n',
            args=['--ask'],
            answer='n\n',
            workdir=folder,
        )
        self.assertEqual(finished.returncode, 0)
        self.assertIn("cancelled. I didn't write this file.", finished.stderr)
        self.assertFalse(os.path.exists(os.path.join(folder, 'written.txt')))


class TheShippedExamples(unittest.TestCase):

    def test_the_language_tests_itself_and_passes(self):
        finished = subprocess.run(
            [sys.executable, '-m', 'bowline_language.cli',
             os.path.join(EXAMPLES, 'tests.bow')],
            cwd=ROOT,
            env=dict(os.environ, PYTHONPATH=ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(finished.returncode, 0, finished.stdout + finished.stderr)
        self.assertIn('0 failed', finished.stdout)

    def test_version_is_what_the_package_says_it_is(self):
        with open(os.path.join(ROOT, 'bowline_language', 'VERSION'),
                  encoding='utf-8') as handle:
            version = handle.read().strip()
        finished = subprocess.run(
            [sys.executable, '-m', 'bowline_language.cli', '--version'],
            cwd=ROOT,
            env=dict(os.environ, PYTHONPATH=ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(finished.returncode, 0)
        self.assertEqual(finished.stdout, 'Bowline ' + version + '\n')


if __name__ == '__main__':
    unittest.main()
