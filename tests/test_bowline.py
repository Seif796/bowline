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


def run_program(source, args=None, answer=None, workdir=None, env=None):
    """Write the program to a folder, run it, and give back the finished run."""
    workdir = workdir or tempfile.mkdtemp()
    path = os.path.join(workdir, 'program.bow')
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(source)
    env = dict(env or os.environ)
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


class CuttingText(unittest.TestCase):
    """split, join and trim: the three commands that read what a person typed."""

    def test_split_cuts_text_into_a_list(self):
        finished = run_program('~ parts : list = split("one two three", " ")\n'
                               '> count(parts)\n'
                               '> at(parts, 2)\n')
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertEqual(finished.stdout, '3\nthree\n')

    def test_join_puts_text_back_together(self):
        finished = run_program('~ parts : list = list("one", "two")\n'
                               '> join(parts, "-")\n')
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertEqual(finished.stdout, 'one-two\n')

    def test_trim_takes_the_spaces_off_both_ends(self):
        finished = run_program('> trim("  padded  ")\n')
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertEqual(finished.stdout, 'padded\n')

    def test_split_needs_something_to_cut_at(self):
        finished = run_program('> split("abc", "")\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stderr,
                         'line 1: "split" needs something to cut at, and "" is nothing. '
                         'Try " " or ",".\n')

    def test_split_cuts_text_not_a_number(self):
        finished = run_program('> split(5, " ")\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stderr, 'line 1: "split" cuts text, and 5 is a number.\n')

    def test_join_needs_text_in_the_list(self):
        finished = run_program('> join(list("a", 2), ",")\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stderr,
                         'line 1: Everything in that list has to be text to join it, and 2 is a '
                         'number at position 1.\n')

    def test_trim_takes_text(self):
        finished = run_program('> trim(5)\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stderr, 'line 1: "trim" takes text, and 5 is a number.\n')

    def test_a_bot_reads_the_command_it_was_sent(self):
        # The shape a Telegram bot needs: cut "/echo hello there" into its
        # words, drop the first one, and put the rest back together.
        finished = run_program('~ said : text = trim("  /echo hello there  ")\n'
                               '~ words : list = split(said, " ")\n'
                               '> at(words, 0)\n'
                               '> join(drop(words, 0), " ")\n')
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertEqual(finished.stdout, '/echo\nhello there\n')


class TheWindowsIcon(unittest.TestCase):
    """bowline --icon: the .bow icon and the double click, for one account."""

    def test_the_icon_ships_inside_the_package(self):
        from bowline_language import bowline_icon
        source = bowline_icon.icon_source()
        self.assertIsNotNone(source, 'the .ico is not inside the package')
        self.assertTrue(os.path.isfile(source))
        self.assertGreater(os.path.getsize(source), 1000)

    def test_nothing_written_has_a_backslash_before_a_quote(self):
        # The bug that started this: \" arrived in the registry as a literal
        # backslash, and Windows could not resolve the icon path.
        from bowline_language import bowline_icon
        for key, name, value in bowline_icon.plan()['values']:
            self.assertNotIn('\\"', value, key)

    def test_the_icon_value_is_a_quoted_path_and_a_position(self):
        from bowline_language import bowline_icon
        values = dict((key, value) for key, name, value in bowline_icon.plan()['values']
                      if key.endswith('DefaultIcon'))
        one = values[bowline_icon.ICON_KEY]
        self.assertTrue(one.startswith('"'), one)
        self.assertTrue(one.endswith('",0'), one)

    def test_the_open_command_passes_the_file(self):
        from bowline_language import bowline_icon
        values = dict((key, value) for key, name, value in bowline_icon.plan()['values']
                      if key.endswith('open\\command'))
        one = values[bowline_icon.OPEN_KEY]
        self.assertTrue(one.endswith('"%1"'), one)
        self.assertIn('bowline-open.bat', one)

    def test_the_opener_opens_the_app_with_the_file(self):
        from bowline_language import bowline_icon
        text = bowline_icon.opener_text()
        self.assertIn('"%~f1"', text)
        self.assertIn('bowline_shell.py', text)
        self.assertIn('\r\n', text)
        self.assertIn('pip install --upgrade bowline-language', text)

    def test_it_says_so_on_a_system_that_has_no_registry(self):
        if os.name == 'nt':
            self.skipTest('this is Windows, where the command really does the work')
        from bowline_language import bowline_icon
        said = []
        code = bowline_icon.set_up(write=said.append)
        self.assertEqual(code, 2)
        self.assertEqual(said, [bowline_icon.ONLY_WINDOWS + '\n'])
        said = []
        code = bowline_icon.take_down(write=said.append)
        self.assertEqual(code, 2)
        self.assertEqual(said, [bowline_icon.ONLY_WINDOWS + '\n'])


class TimeAndLuck(unittest.TestCase):
    """random and now: a die to roll and a clock to read."""

    def test_random_stays_inside_what_was_asked(self):
        finished = run_program('* 20 {\n  > random(6)\n}\n')
        self.assertEqual(finished.returncode, 0, finished.stderr)
        draws = [int(one) for one in finished.stdout.split()]
        self.assertEqual(len(draws), 20)
        self.assertTrue(all(0 <= one <= 5 for one in draws))
        self.assertGreater(len(set(draws)), 1)

    def test_random_of_one_is_always_zero(self):
        finished = run_program('* 5 {\n  > random(1)\n}\n')
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertEqual(finished.stdout, '0\n0\n0\n0\n0\n')

    def test_random_needs_a_number_to_choose_from(self):
        finished = run_program('> random(0)\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stderr,
                         'line 1: "random" needs 1 or more to choose from, and 0 is not one.\n')

    def test_random_needs_a_whole_number(self):
        finished = run_program('> random(2.5)\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stderr, 'line 1: "random" needs a whole number, and 2.5 is not one.\n')

    def test_random_needs_a_number(self):
        finished = run_program('> random("six")\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stderr,
                         'line 1: "random" needs how many numbers to choose from, like: random(6), '
                         'and "six" is text.\n')

    def test_now_gives_the_parts_of_the_time(self):
        finished = run_program('~ clock : map = now()\n'
                               '> at(clock, "date")\n'
                               '> at(clock, "time")\n'
                               '> at(clock, "weekday")\n'
                               '> at(clock, "stamp")\n')
        self.assertEqual(finished.returncode, 0, finished.stderr)
        lines = finished.stdout.strip().split('\n')
        self.assertRegex(lines[0], r'^\d{4}-\d{2}-\d{2}$')
        self.assertRegex(lines[1], r'^\d{2}:\d{2}:\d{2}$')
        self.assertTrue(lines[2].isalpha())
        self.assertTrue(lines[3].isdigit())

    def test_now_takes_nothing(self):
        finished = run_program('> now(1)\n')
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stderr, 'line 1: "now" takes nothing between its brackets, like: now()\n')


class ATelegramBot(unittest.TestCase):
    """The network the language already has, end to end, against a stand-in server."""

    def setUp(self):
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        self.sent = []
        self.polls = 0
        self.refuse = None
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *pieces):
                pass

            def do_POST(self):
                length = int(self.headers.get('content-length') or 0)
                body = self.rfile.read(length).decode('utf-8', 'replace')
                if outer.refuse is not None:
                    reply = outer.refuse
                elif self.path.endswith('/getUpdates'):
                    outer.polls += 1
                    if outer.polls == 1:
                        result = [{'update_id': 7, 'message': {
                            'message_id': 1, 'chat': {'id': 42},
                            'from': {'username': 'seif'}, 'text': 'hi'}}]
                    else:
                        result = []
                    reply = {'ok': True, 'result': result}
                elif self.path.endswith('/sendMessage'):
                    outer.sent.append(json.loads(body))
                    reply = {'ok': True, 'result': {'message_id': 11, 'chat': {'id': 42}, 'text': 'x'}}
                else:
                    reply = {'ok': False, 'error_code': 404, 'description': 'Not Found'}
                data = json.dumps(reply).encode()
                self.send_response(200)
                self.send_header('content-type', 'application/json')
                self.send_header('content-length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.address = 'http://127.0.0.1:' + str(self.server.server_address[1])

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_an_echo_bot_reads_and_answers_a_message(self):
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, 'tg.key'), 'w', encoding='utf-8') as handle:
            handle.write('TESTTOKEN\n')
        finished = run_program(
            '~ key : secret = @secret "tg.key"\n'
            '~ bot : connector = telegram(key)\n'
            '~ polls : number = 0\n'
            '* polls < 2 {\n'
            '  ~ messages : list = @listen bot\n'
            '  % message in messages {\n'
            '    ~ said : text = at(message, "text")\n'
            '    @answer bot message "you said: " + said\n'
            '  }\n'
            '  polls = polls + 1\n'
            '}\n',
            workdir=folder,
            env={'BOWLINE_TELEGRAM_ADDRESS': self.address},
        )
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertEqual(self.sent, [{'chat_id': 42, 'text': 'you said: hi'}])
        self.assertNotIn('TESTTOKEN', finished.stdout + finished.stderr)

    def test_a_refusal_from_telegram_names_the_token_file_and_not_the_token(self):
        self.refuse = {'ok': False, 'error_code': 401, 'description': 'Unauthorized'}
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, 'tg.key'), 'w', encoding='utf-8') as handle:
            handle.write('BADTOKEN\n')
        finished = run_program(
            '~ key : secret = @secret "tg.key"\n'
            '~ bot : connector = telegram(key)\n'
            '~ messages : list = @listen bot\n',
            workdir=folder,
            env={'BOWLINE_TELEGRAM_ADDRESS': self.address},
        )
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stderr,
                         'line 3: Telegram said no (401): Unauthorized. The token in "tg.key" is the '
                         'first thing to check, then that the bot has been started in a chat.\n')
        self.assertNotIn('BADTOKEN', finished.stdout + finished.stderr)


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


FAKE_APP = r"""import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bowline_laptop

args = sys.argv[1:]
folder = args[args.index('--inbox') + 1] if '--inbox' in args else bowline_laptop.default_inbox()
os.makedirs(os.path.join(folder, 'done'), exist_ok=True)
bowline_laptop.touch_app(folder)
end = time.time() + 25
while time.time() < end:
    bowline_laptop.touch_app(folder)
    for name in sorted(os.listdir(folder)):
        if not name.endswith('.job'):
            continue
        path = os.path.join(folder, name)
        busy = os.path.join(folder, name[:-4] + '.busy')
        try:
            os.replace(path, busy)
        except OSError:
            continue
        token = bowline_laptop.ensure_token(folder)
        try:
            command, where, code, output = bowline_laptop.run_job(busy, os.getcwd(), token)
        except bowline_laptop.LaptopProblem as problem:
            command, code, output = '', 126, 'the app did not run that job: ' + str(problem) + '\n'
        bowline_laptop.log_job(folder, name, 'ran' if code != 126 else 'refused', code, command)
        bowline_laptop.write_answer(os.path.join(folder, 'done', name[:-4] + '.out'), code, output)
        try:
            os.remove(busy)
        except OSError:
            pass
    time.sleep(0.05)
bowline_laptop.clear_app(folder)
"""


def wait_for_heartbeat(folder, seconds=10):
    """Wait until something is playing the app in that inbox."""
    sys.path.insert(0, os.path.join(ROOT, 'bowline_language'))
    import bowline_laptop
    end = time.time() + seconds
    while time.time() < end:
        if bowline_laptop.app_is_running(folder):
            return True
        time.sleep(0.05)
    return False


def play_the_app(folder):
    """Start a stand-in app watching that inbox, and wait until it is awake."""
    os.makedirs(os.path.join(folder, 'done'), exist_ok=True)
    home = tempfile.mkdtemp()
    script = os.path.join(home, 'fake_app.py')
    with open(script, 'w', encoding='utf-8') as handle:
        handle.write(FAKE_APP)
    environment = dict(os.environ)
    environment['PYTHONPATH'] = os.path.join(ROOT, 'bowline_language')
    process = subprocess.Popen([sys.executable, script, '--inbox', folder],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               env=environment)
    if not wait_for_heartbeat(folder):
        process.terminate()
        raise AssertionError('the stand-in app never said it was there')
    return process


def start_real_app(inbox, seconds=30):
    """Start the real Bowline app watching that inbox, and wait until it is there."""
    os.makedirs(os.path.join(inbox, 'done'), exist_ok=True)
    process = subprocess.Popen(
        [sys.executable, os.path.join(ROOT, 'bowline_language', 'bowline_shell.py'),
         '--inbox', inbox],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if not wait_for_heartbeat(inbox, seconds=seconds):
        process.kill()
        raise AssertionError('the app never said it was there')
    return process


def wait_for_answer(inbox, stem, seconds=25):
    path = os.path.join(inbox, 'done', stem + '.out')
    end = time.time() + seconds
    while time.time() < end:
        if os.path.exists(path):
            with open(path, encoding='utf-8') as handle:
                return handle.read()
        time.sleep(0.05)
    return ''


def stop_the_app(process):
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()


class TheLaptop(unittest.TestCase):
    """@laptop ... @laptopstop: the app runs the lines, and nothing else does."""

    def test_the_app_runs_the_lines_and_shows_each_one(self):
        inbox = tempfile.mkdtemp()
        app = play_the_app(inbox)
        try:
            finished = run_program(
                '> "before"\n'
                '@laptop\n'
                'echo hello from the laptop\n'
                '@laptopstop\n'
                '> "after"\n',
                args=['--laptop', 'inbox', inbox],
            )
        finally:
            stop_the_app(app)
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertEqual(finished.stdout,
                         'before\n'
                         'laptop> echo hello from the laptop\n'
                         'hello from the laptop\n'
                         'after\n')

    def test_the_lines_run_where_the_program_is(self):
        inbox = tempfile.mkdtemp()
        app = play_the_app(inbox)
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, 'marker.txt'), 'w', encoding='utf-8') as handle:
            handle.write('here\n')
        try:
            finished = run_program(
                '@laptop\n'
                'cat marker.txt\n'
                '@laptopstop\n',
                args=['--laptop', 'inbox', inbox],
                workdir=folder,
            )
        finally:
            stop_the_app(app)
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertEqual(finished.stdout, 'laptop> cat marker.txt\nhere\n')

    def test_a_line_is_taken_exactly_as_it_was_written(self):
        # Braces, quotes and a # inside the line are the laptop's business, not
        # Bowline's: nothing between @laptop and @laptopstop is parsed.
        inbox = tempfile.mkdtemp()
        app = play_the_app(inbox)
        folder = tempfile.mkdtemp()
        try:
            finished = run_program(
                '@laptop\n'
                'echo "{ not a block }" > brace.txt\n'
                '@laptopstop\n'
                '> @read "brace.txt"\n',
                args=['--laptop', 'inbox', inbox],
                workdir=folder,
            )
        finally:
            stop_the_app(app)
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
        inbox = tempfile.mkdtemp()
        app = play_the_app(inbox)
        try:
            finished = run_program(
                '@laptop\n'
                'echo one\n'
                'exit 3\n'
                'echo never\n'
                '@laptopstop\n'
                '> "never either"\n',
                args=['--laptop', 'inbox', inbox],
            )
        finally:
            stop_the_app(app)
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(finished.stdout,
                         'laptop> echo one\none\n'
                         'laptop> exit 3\n')
        self.assertTrue(finished.stderr.endswith(
            'line 3: the laptop command failed (exit code 3): exit 3\n'), finished.stderr)

    def test_asking_shows_every_line_once_and_waits_for_one_yes(self):
        inbox = tempfile.mkdtemp()
        app = play_the_app(inbox)
        folder = tempfile.mkdtemp()
        try:
            finished = run_program(
                '@laptop\n'
                'echo one > written.txt\n'
                'echo two >> written.txt\n'
                '@laptopstop\n',
                args=['--ask', '--laptop', 'inbox', inbox],
                answer='y\n',
                workdir=folder,
            )
        finally:
            stop_the_app(app)
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertIn('Bowline wants to run these commands on the laptop', finished.stdout)
        self.assertIn('echo one > written.txt', finished.stdout)
        with open(os.path.join(folder, 'written.txt'), encoding='utf-8') as handle:
            self.assertEqual(handle.read(), 'one\ntwo\n')

    def test_anything_but_yes_skips_the_whole_block(self):
        inbox = tempfile.mkdtemp()
        app = play_the_app(inbox)
        folder = tempfile.mkdtemp()
        try:
            finished = run_program(
                '@laptop\n'
                'echo one > written.txt\n'
                '@laptopstop\n',
                args=['--ask', '--laptop', 'inbox', inbox],
                answer='n\n',
                workdir=folder,
            )
        finally:
            stop_the_app(app)
        self.assertEqual(finished.returncode, 0)
        self.assertIn("cancelled. I didn't run these commands on the laptop.", finished.stderr)
        self.assertFalse(os.path.exists(os.path.join(folder, 'written.txt')))

    def test_nothing_runs_when_the_app_is_not_installed(self):
        # A copy of the interpreter with no app beside it: not one line may run,
        # and the run has to say how to get the app.
        folder = tempfile.mkdtemp()
        for name in ['bowline.py', 'bowline_laptop.py']:
            with open(os.path.join(ROOT, 'bowline_language', name), 'rb') as handle:
                source = handle.read()
            with open(os.path.join(folder, name), 'wb') as handle:
                handle.write(source)
        with open(os.path.join(folder, 'program.bow'), 'w', encoding='utf-8') as handle:
            handle.write('@laptop\ntouch made-by-laptop.txt\n@laptopstop\n')
        finished = subprocess.run(
            [sys.executable, os.path.join(folder, 'bowline.py'), 'program.bow'],
            cwd=folder, capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(finished.returncode, 1)
        self.assertEqual(
            finished.stderr,
            'line 1: @laptop needs the Bowline app, and the app is not beside this interpreter. '
            'Install it with: pip install bowline-language  (or from '
            'https://bowline.pages.dev/#install), then run this file again. Nothing ran on the '
            'laptop.\n')
        self.assertFalse(os.path.exists(os.path.join(folder, 'made-by-laptop.txt')))

    def test_a_closed_app_is_opened_and_runs_the_lines(self):
        # The app is installed but closed: the interpreter opens it, waits for it
        # to say it is there, and then hands the lines over.
        folder = tempfile.mkdtemp()
        for name in ['bowline.py', 'bowline_laptop.py']:
            with open(os.path.join(ROOT, 'bowline_language', name), 'rb') as handle:
                source = handle.read()
            with open(os.path.join(folder, name), 'wb') as handle:
                handle.write(source)
        with open(os.path.join(folder, 'bowline_shell.py'), 'w', encoding='utf-8') as handle:
            handle.write(FAKE_APP)
        with open(os.path.join(folder, 'program.bow'), 'w', encoding='utf-8') as handle:
            handle.write('@laptop\necho opened for me\n@laptopstop\n')
        finished = subprocess.run(
            [sys.executable, os.path.join(folder, 'bowline.py'), 'program.bow'],
            cwd=folder, capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertIn('the Bowline app is not open, so I am opening it', finished.stderr)
        self.assertEqual(finished.stdout, 'laptop> echo opened for me\nopened for me\n')

    def test_the_app_runs_a_laptop_block_in_a_program_it_started(self):
        # The app itself runs a file: the program's @laptop lines come back to
        # this same window, which is the app, and it runs them there.
        folder = tempfile.mkdtemp()
        program = os.path.join(folder, 'program.bow')
        with open(program, 'w', encoding='utf-8') as handle:
            handle.write('> "start"\n@laptop\necho run by the app\n@laptopstop\n> "end"\n')
        finished = subprocess.run(
            [sys.executable, os.path.join(ROOT, 'bowline_language', 'bowline_shell.py'), program],
            cwd=folder, capture_output=True, text=True, timeout=120, input='',
        )
        self.assertEqual(finished.returncode, 0, finished.stdout + finished.stderr)
        self.assertIn('laptop> echo run by the app', finished.stdout)
        self.assertIn('run by the app', finished.stdout)
        self.assertIn('end', finished.stdout)

    def test_a_job_without_the_mark_is_refused(self):
        # Something else drops a file in the inbox. It is not a job Bowline
        # wrote, so the app says so and runs nothing.
        inbox = tempfile.mkdtemp()
        marker = os.path.join(inbox, 'forged.txt')
        with open(os.path.join(inbox, 'forged.job'), 'w', encoding='utf-8') as handle:
            handle.write('touch ' + marker + '\n')
        app = start_real_app(inbox)
        try:
            answer = wait_for_answer(inbox, 'forged')
        finally:
            stop_the_app(app)
        self.assertIn('exit 126', answer)
        self.assertIn('not a job Bowline wrote', answer)
        self.assertFalse(os.path.exists(marker))
        with open(os.path.join(inbox, 'jobs.log'), encoding='utf-8') as handle:
            self.assertIn('refused', handle.read())

    def test_a_job_with_the_wrong_token_is_refused(self):
        inbox = tempfile.mkdtemp()
        marker = os.path.join(inbox, 'forged.txt')
        with open(os.path.join(inbox, 'forged.job'), 'w', encoding='utf-8') as handle:
            handle.write('bowline-laptop 1\ntoken not-this-installs-token\n'
                         'touch ' + marker + '\n')
        app = start_real_app(inbox)
        try:
            answer = wait_for_answer(inbox, 'forged')
        finally:
            stop_the_app(app)
        self.assertIn('exit 126', answer)
        self.assertIn("does not carry this app's token", answer)
        self.assertFalse(os.path.exists(marker))

    def test_the_inbox_is_private_and_has_its_own_token(self):
        if os.name == 'nt':
            self.skipTest('Windows has no file modes; the folder inherits the account')
        inbox = tempfile.mkdtemp()
        app = start_real_app(inbox)
        try:
            wait_for_heartbeat(inbox)
            mode = oct(os.stat(inbox).st_mode & 0o777)
            token = os.path.join(inbox, '.token')
            self.assertEqual(mode, '0o700')
            self.assertTrue(os.path.exists(token))
            self.assertEqual(oct(os.stat(token).st_mode & 0o777), '0o600')
            with open(token, encoding='utf-8') as handle:
                self.assertGreaterEqual(len(handle.read().strip()), 32)
            self.assertEqual(oct(os.stat(os.path.join(inbox, 'done')).st_mode & 0o777), '0o700')
        finally:
            stop_the_app(app)

    def test_the_app_writes_down_every_job_it_runs(self):
        folder = tempfile.mkdtemp()
        program = os.path.join(folder, 'program.bow')
        with open(program, 'w', encoding='utf-8') as handle:
            handle.write('@laptop\necho logged line\n@laptopstop\n')
        finished = subprocess.run(
            [sys.executable, os.path.join(ROOT, 'bowline_language', 'bowline_shell.py'), program],
            cwd=folder, capture_output=True, text=True, timeout=120, input='',
        )
        self.assertEqual(finished.returncode, 0, finished.stdout + finished.stderr)
        inbox = os.path.join(ROOT, 'bowline_language', 'inbox')
        with open(os.path.join(inbox, 'jobs.log'), encoding='utf-8') as handle:
            log = handle.read()
        self.assertIn('ran exit 0 echo logged line', log)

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
