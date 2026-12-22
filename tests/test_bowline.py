"""Tests for the Bowline interpreter.

Each test runs a small program the way a person would, with
`python3 -m bowline_language.cli`, and checks what comes back. The messages are
part of the language, so they are checked word for word.
"""

import os
import subprocess
import sys
import tempfile
import threading
import time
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


class TheLaptop(unittest.TestCase):
    """@laptop ... @laptopstop: the lines between them run on the laptop as written."""

    def test_a_laptop_block_runs_its_lines_and_shows_each_one(self):
        finished = run_program(
            '> "before"\n'
            '@laptop\n'
            'echo hello from the laptop\n'
            '@laptopstop\n'
            '> "after"\n'
        )
        self.assertEqual(finished.returncode, 0)
        self.assertEqual(finished.stdout,
                         'before\n'
                         'laptop> echo hello from the laptop\n'
                         'hello from the laptop\n'
                         'after\n')

    def test_the_lines_run_where_the_program_is(self):
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, 'marker.txt'), 'w', encoding='utf-8') as handle:
            handle.write('here\n')
        finished = run_program(
            '@laptop\n'
            'cat marker.txt\n'
            '@laptopstop\n',
            workdir=folder,
        )
        self.assertEqual(finished.returncode, 0)
        self.assertEqual(finished.stdout, 'laptop> cat marker.txt\nhere\n')

    def test_a_line_is_taken_exactly_as_it_was_written(self):
        # Braces, quotes and a # inside the line are the laptop's business, not
        # Bowline's: nothing between @laptop and @laptopstop is parsed.
        folder = tempfile.mkdtemp()
        finished = run_program(
            '@laptop\n'
            'echo "{ not a block }" > brace.txt\n'
            '@laptopstop\n'
            '> @read "brace.txt"\n',
            workdir=folder,
        )
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertEqual(finished.stdout,
                         'laptop> echo "{ not a block }" > brace.txt\n'
                         '{ not a block }\n')

    def test_a_missing_laptopstop_is_a_mistake_that_names_the_laptop(self):
        finished = run_program('> "one"\n@laptop\necho hi\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stderr,
                         'line 2: This @laptop was never closed. Every @laptop needs @laptopstop on a '
                         'line of its own, after the commands it runs.\n')

    def test_a_laptopstop_with_nothing_open_is_a_mistake(self):
        finished = run_program('@laptopstop\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stderr,
                         'line 1: @laptopstop has no @laptop to close. Write @laptop on a line of its '
                         'own before the commands, and @laptopstop after them.\n')

    def test_a_second_laptop_inside_one_is_a_mistake(self):
        finished = run_program('@laptop\n@laptop\n@laptopstop\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stderr,
                         'line 2: This is a second @laptop, and the one on line 1 is still open. Close '
                         'it with @laptopstop first, or write the line as a command if the laptop '
                         'should run it.\n')

    def test_words_after_laptop_are_a_mistake(self):
        finished = run_program('@laptop now\necho hi\n@laptopstop\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stderr,
                         'line 1: Write "@laptop" on a line of its own, with nothing after it: @laptop '
                         'above the commands, @laptopstop under them.\n')

    def test_an_empty_laptop_block_is_a_mistake(self):
        finished = run_program('@laptop\n@laptopstop\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stderr,
                         'line 1: @laptop has nothing under it. Write the commands on the lines under '
                         'it, and @laptopstop after them.\n')

    def test_a_failing_line_stops_the_run_on_its_own_line(self):
        finished = run_program(
            '@laptop\n'
            'echo one\n'
            'exit 3\n'
            'echo never\n'
            '@laptopstop\n'
            '> "never either"\n'
        )
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stdout,
                         'laptop> echo one\none\n'
                         'laptop> exit 3\n')
        self.assertEqual(finished.stderr,
                         'line 3: the laptop command failed (exit code 3): exit 3\n')

    def test_asking_shows_every_line_once_and_waits_for_one_yes(self):
        folder = tempfile.mkdtemp()
        finished = run_program(
            '@laptop\n'
            'echo one > written.txt\n'
            'echo two >> written.txt\n'
            '@laptopstop\n',
            args=['--ask'],
            answer='y\n',
            workdir=folder,
        )
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertIn('Bowline wants to run these commands on the laptop', finished.stdout)
        self.assertIn('echo one > written.txt', finished.stdout)
        with open(os.path.join(folder, 'written.txt'), encoding='utf-8') as handle:
            self.assertEqual(handle.read(), 'one\ntwo\n')

    def test_anything_but_yes_skips_the_whole_block(self):
        folder = tempfile.mkdtemp()
        finished = run_program(
            '@laptop\n'
            'echo one > written.txt\n'
            '@laptopstop\n',
            args=['--ask'],
            answer='n\n',
            workdir=folder,
        )
        self.assertEqual(finished.returncode, 0)
        self.assertIn("cancelled. I didn't run these commands on the laptop.", finished.stderr)
        self.assertFalse(os.path.exists(os.path.join(folder, 'written.txt')))

    def test_a_block_that_is_not_on_the_laptop_goes_through_the_app_inbox(self):
        # A run somewhere else, and the Bowline app open on the laptop: the
        # lines travel as .job files in the app's inbox and the answers come
        # back as .out files. This plays the app's part with its own code.
        sys.path.insert(0, os.path.join(ROOT, 'bowline_language'))
        import bowline_laptop
        import bowline_language
        folder = tempfile.mkdtemp()
        inbox = os.path.join(folder, 'inbox')
        os.makedirs(os.path.join(inbox, 'done'))
        place = os.path.join(folder, 'work')
        os.makedirs(place)

        seen = []
        finished = []

        def app():
            end = time.time() + 20
            while time.time() < end and not finished:
                for name in sorted(os.listdir(inbox)):
                    if not name.endswith('.job'):
                        continue
                    path = os.path.join(inbox, name)
                    busy = os.path.join(inbox, name[:-4] + '.busy')
                    try:
                        os.replace(path, busy)
                    except OSError:
                        continue
                    command, where, code, output = bowline_laptop.run_job(busy, place)
                    seen.append(command)
                    bowline_laptop.write_answer(os.path.join(inbox, 'done', name[:-4] + '.out'),
                                                code, output)
                    os.remove(busy)
                time.sleep(0.05)

        thread = threading.Thread(target=app, daemon=True)
        thread.start()
        try:
            output = bowline_language.run(
                '@laptop\necho through the inbox\n@laptopstop\n',
                folder=place,
                laptop={'mode': 'inbox', 'folder': inbox},
            )
        finally:
            finished.append(True)
            thread.join(timeout=2)

        self.assertEqual(output, 'laptop> echo through the inbox\nthrough the inbox\n')
        self.assertEqual(seen, ['echo through the inbox'])
        self.assertEqual(os.listdir(os.path.join(inbox, 'done')), [])

    def test_the_answer_says_when_the_app_is_not_open(self):
        sys.path.insert(0, os.path.join(ROOT, 'bowline_language'))
        import bowline_laptop
        import bowline_language
        folder = tempfile.mkdtemp()
        inbox = os.path.join(folder, 'inbox')
        os.makedirs(os.path.join(inbox, 'done'))
        was = bowline_laptop.CLAIM_SECONDS
        bowline_laptop.CLAIM_SECONDS = 0.3
        try:
            with self.assertRaises(bowline_language.BowlineError) as caught:
                bowline_language.run(
                    '@laptop\necho nobody home\n@laptopstop\n',
                    folder=folder,
                    laptop={'mode': 'inbox', 'folder': inbox},
                )
        finally:
            bowline_laptop.CLAIM_SECONDS = was
        self.assertIn('the Bowline app is not open on the laptop', caught.exception.message)

    def test_the_package_runs_with_python_dash_m(self):
        # The Windows fix: bowline.exe can be off the PATH, but "python -m
        # bowline_language" always works, because Python is on it.
        finished = subprocess.run(
            [sys.executable, '-m', 'bowline_language', '--version'],
            cwd=ROOT,
            env=dict(os.environ, PYTHONPATH=ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(finished.returncode, 0)
        self.assertTrue(finished.stdout.startswith('Bowline 4.'))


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
