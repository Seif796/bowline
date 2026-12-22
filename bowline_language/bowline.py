#!/usr/bin/env python3
# bowline.py - Bowline, a small language that wants you to be careful.
#
# This is the reference implementation. bowline.js is the same language in
# JavaScript, and it lives inside the VS Code extension. The two agree byte for
# byte: same grammar, same statements, same strict rules, same error messages,
# same exact decimals.
#
# Run a file:          bowline hello.bow
# Asking first:        bowline --ask control.bow
# Without the launcher: python3 bowline.py hello.bow
#
# A Bowline file has one statement per line, and a sigil starts each one:
#
#     ~  ties a name to a value      ~ name : text = "Sofa"
#     >  sends a value out           > "hello " + name
#     @  calls the machine           @run "echo hi"
#     @laptop ... @laptopstop        the lines between them are commands for the
#                                   laptop, run exactly as written
#     ?  decides                     ? age > 12 { ... }
#     ?send / ?receive              a hidden message: ?send "meet me at seven"
#     !  the other path              ! { ... }
#     *  repeats                     * 3 { ... }   or: * x < 10 { ... }
#     ^  defines a command           ^ double(n : number) : number { ... }
#     <  gives a value back          < n * 2
#     %  walks through a collection  % note in notes { ... }
#     &  answers one address         & "GET" "/notes" (request : map) { ... }
#
# and the rest follows from them:
#
#     ~ age : number = 13            declare (the type is required)
#     age = 14                       change an existing variable, same type
#     ~ notes : list = list("a", "b")    a list of values, in order
#     ~ person : map = map("name", "Sofa")   a map from text to a value
#     ~ first : text = at(notes, 0)      one thing out of a list or a map
#     notes = add(notes, "c")        a new list with one more at the end
#     notes = put(notes, 0, "z")     a new collection with one thing set
#     notes = drop(notes, 0)         a new collection without one thing
#     > count(notes)                 how many things are in it
#     ? has(notes, "a") { ... }      whether it holds something
#     ~ roll : number = random(6)       a whole number from 0 to 5
#     ~ clock : map = now()             the time now: text, date, time, weekday, stamp
#     ~ parts : list = split(text, " ")   text cut into a list at every separator
#     ~ line : text = join(parts, " ")    a list of text put back together
#     ~ clean : text = trim(text)        text with the spaces at either end taken off
#     ~ word : text = tojson(notes)  a value written as JSON text
#     ~ back : list = fromjson(word) JSON text read back as a value
#     @laptop                       the lines under it run on the laptop, as written
#     dir
#     @laptopstop                   and the run is Bowline again
#     @write "note.txt" "hello"      put text in a file
#     ~ note : text = @read "note.txt"   read a file back
#     ~ lines : list = @lines "note.txt" read a file as a list of lines
#     @open "note.txt"               open a file with its default app
#     @canvas "art.html" pieces      draw moving shapes on a page, and open it
#     @wait 2                        pause for two seconds
#     @serve 8080 "site"             serve a folder at http://localhost:8080
#     ~ res : map = @get "https://example.com"   ask the network: status, headers, body
#     ~ res : map = @post "https://example.com" "application/json" tojson(person)
#     @use "lib.bow"                 bring another file's commands into this one
#     ?send "meet me at seven"      show a code that holds a message
#     ?receive "bl1-..."            show the message a code holds
#     ?receive "bl1-..." "a password"   the same, for a code with a password on it
#     greet("Sofa", 13)              call a command you defined with ^
#     # a comment                    ignored to the end of the line
#
# A list and a map are values like any other, with their own type words: list
# and map. Nothing is ever changed in place: add, put and drop give back a new
# collection, so a value you are holding can't change behind your back. JSON is
# the text form of a value (tojson and fromjson), and a list or a map shows as
# its JSON, so > and @write need no special case for them.
#
# `>` and `<` each mean two things, and POSITION decides which:
#     at the START of a statement   > shows a value,  < gives a value back
#     INSIDE a value                > is greater than, < is less than
# So "> a > b" shows whether a is greater than b, and "> a" on its own shows a.
# The same rule covers `!` (otherwise at the start of a line, not inside a
# value) and `*` (repeat at the start of a line, multiply inside a value).
#
# A repeat takes one value after the `*`, and what that value is decides how it
# repeats. A whole number is a count: "* 3 { ... }" runs the block three times,
# and "* 0 { ... }" runs it none. A truth is a condition: "* x < 10 { ... }"
# asks it again before every pass and runs the block while the answer is true,
# so something inside the block has to change what it asks about. A loop that
# never ends is stopped after a million passes, with a sentence on that line,
# because a program that hangs teaches nobody anything.
#
# Bowline does what a program says. Asking is off unless the person turns it on,
# with --ask in the terminal or :ask in the shell, and nothing inside a file can
# turn it either way: a .bow file can arrive from anywhere, so the file itself
# never gets a say in whether it is asked about.
#
# Bowline has five moving parts, in this order:
#     1. the lexer     cuts a line into tokens (number, text, name, symbol)
#     2. the parser    turns the tokens into a small tree
#     3. the evaluator walks the tree and works out the value
#     4. the built-ins are the few things that reach outside the program
#     5. the runner    reads the file line by line and stops at the first error
#
# Numbers: a whole number is an int and is always exact. A decimal is a
# (c, e) pair meaning c * 10^e, also always exact. There is no floating point
# anywhere in Bowline, so 0.1 + 0.2 really is 0.3 and never 0.30000000000000004.

import os
import re
import errno
import random
import time
import sys
import math
import shutil
import signal
import socket
import subprocess
import urllib.error
import urllib.parse
import urllib.request

# The laptop side of @laptop. bowline.py runs both as part of the package and on
# its own (python3 bowline.py file.bow), so this import has to work both ways.
try:
    from . import bowline_laptop as laptop
except (ImportError, ValueError):
    import bowline_laptop as laptop

# The version of the language. The shell reads the same number from
# package.json, and the extension manifest carries it too.
BOWLINE_VERSION = '4.9.1'

TYPES = ['text', 'number', 'truth', 'list', 'map', 'secret', 'connector']
BUILTINS = ['run', 'write', 'read', 'lines', 'open', 'wait', 'serve', 'get', 'post', 'use', 'canvas',
            'secret', 'listen', 'answer', 'try', 'test', 'retry', 'every', 'cron', 'queue',
            'log', 'env', 'doc', 'trace']
# The methods a & route can answer, written the way HTTP writes them.
METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS']
# Words Bowline itself needs, so they can't be used as variable names.
KEYWORDS = ['text', 'number', 'truth', 'list', 'map', 'secret', 'connector',
            'true', 'false', 'on', 'off']
# The two lines that put a run into laptop mode and take it out again. They are
# read before anything else, because what is between them is not Bowline.
LAPTOP_MARK = '@laptop'
LAPTOP_STOP = '@laptopstop'
# The commands that come with Bowline. They give a value back, so they look
# like a call, and a name like "at" can't also be a variable or a command of
# your own: one name, one meaning.
BUILTIN_COMMANDS = ['list', 'map', 'at', 'put', 'add', 'count', 'has', 'drop',
                    'tojson', 'fromjson', 'response', 'split', 'join', 'trim',
                    'random', 'now', 'telegram', 'discord', 'service']

# Bowline keeps numbers exact. Decimals get this many digits before it refuses
# to work with a number any more, instead of quietly cutting it short.
PRECISION = 200

# A command that calls itself has to stop somewhere. This is where Bowline says
# so, instead of dying with a stack overflow nobody can read.
MAX_DEPTH = 200

# A * that repeats while something is true has to stop somewhere too, or the
# program would sit there for ever. This is how many passes Bowline allows
# before it says the loop is not going to end.
MAX_PASSES = 1000000

# One Bowline command call is a handful of Python frames, so Python's own limit has
# to sit well above Bowline's, or Python would stop first and the message would be
# about Python instead of about the program.
sys.setrecursionlimit(20000)

YES = ['y', 'yes']

# Bowline does what it is asked, and asking is off unless the person turns it
# on. A file can't turn it either way: that is the person's decision, so the
# only ways in are --ask in the terminal and :ask in the shell.
ASK_FROM_PERSON = ('A file can\'t change its own questions. Only the person running it can, '
                   'with --ask in the terminal, or :ask in the shell.')


# ---------------------------------------------------------------------------
# 0. THE ERRORS: every mistake carries the line number and plain words.
# ---------------------------------------------------------------------------

# A program of more than one file has to say which file a line is in, or the
# line number on its own is a guess. The main file leaves this empty, so its
# messages read exactly as they always did.
CURRENT_FILE = [None]


class BowlineError(Exception):
    def __init__(self, line, message, kind=None):
        where = (CURRENT_FILE[0] + ' ') if CURRENT_FILE[0] else ''
        Exception.__init__(self, where + 'line ' + str(line) + ': ' + message)
        self.line = line
        self.detail = message
        self.file = CURRENT_FILE[0]
        self.message = where + 'line ' + str(line) + ': ' + message
        # "reach" is the one kind a @retry will try again: the network failed,
        # which is not the same as the program being wrong.
        self.kind = kind


# < gives a value back, and it has to travel up through every block between
# the < and the ^ that owns it. This carries it.
class BowlineReturn(Exception):
    def __init__(self, value, line):
        Exception.__init__(self, 'return')
        self.value = value
        self.line = line


# @serve was stopped (Ctrl+C, or the stop button in VS Code). It ends the run
# politely instead of looking like a crash.
class BowlineStop(Exception):
    pass


# ---------------------------------------------------------------------------
# 1. THE LEXER: cuts one line of text into tokens.
# ---------------------------------------------------------------------------

# Longest first, so "==" is never read as "=" then "=".
SYMBOLS = ['==', '!=', '<=', '>=', '&&', '||',
           '~', '>', '@', '?', '!', '*', '^', '<', '%', '&',
           '+', '-', '/', '(', ')', '{', '}', ',', ':', '=']


def is_letter(ch):
    return ch.isalpha()


def is_letter_or_digit(ch):
    return ch.isalnum()


def unknown_character(ch):
    if ch == '|':
        return 'I don\'t know the character "|". For or, write ||. Bowline has no word for or.'
    return ('I don\'t know the character "' + ch + '". I know numbers, text in "quotes", names, and '
            'the symbols ~ > @ ? ! * ^ < % & + - / ( ) { } , : = == != <= >= && ||')


def two_chars(text, i):
    if i + 1 < len(text):
        return text[i:i + 2]
    return text[i]


def lex(text, line):
    # Turn '~ x : number = 5' into [('symbol','~'), ('name','x'), ('symbol',':'),
    # ('name','number'), ('symbol','='), ('number',5)].
    tokens = []
    i = 0
    while i < len(text):
        ch = text[i]

        if ch == ' ' or ch == '\t':
            i += 1
        elif ch == '#':
            break  # a comment runs to the end of the line
        elif ch.isdigit() and ch.isascii():
            start = i
            while i < len(text) and text[i].isdigit() and text[i].isascii():
                i += 1
            if i < len(text) and text[i] == '.':
                i += 1
                if i >= len(text) or not (text[i].isdigit() and text[i].isascii()):
                    raise BowlineError(line, '"' + text[start:i] +
                                    '" is not a number. After the dot I need a digit, like 3.5.')
                while i < len(text) and text[i].isdigit() and text[i].isascii():
                    i += 1
            tokens.append(('number', make_number(text[start:i])))
        elif is_letter(ch) or ch == '_':
            start = i
            while i < len(text) and (is_letter_or_digit(text[i]) or text[i] == '_'):
                i += 1
            tokens.append(('name', text[start:i]))
        elif ch == '"':
            # Text runs to the next " that is not escaped. Inside text, \" is a
            # quote, \n is a new line and \\ is a backslash. Anything else after
            # a backslash is a mistake, not something to guess at.
            value = ''
            closed = False
            i += 1
            while i < len(text):
                one = text[i]
                if one == '\\':
                    nxt = text[i + 1] if i + 1 < len(text) else ''
                    if nxt == '"':
                        value += '"'
                    elif nxt == 'n':
                        value += '\n'
                    elif nxt == '\\':
                        value += '\\'
                    elif nxt == '':
                        raise BowlineError(line, 'This text ends with a backslash. To write a backslash, '
                                        'write \\\\ . Text looks like "hello".')
                    else:
                        raise BowlineError(line, 'I don\'t know the escape "\\' + nxt + '". I know \\" for a '
                                        'quote, \\n for a new line and \\\\ for a backslash.')
                    i += 2
                elif one == '"':
                    closed = True
                    i += 1
                    break
                else:
                    value += one
                    i += 1
            if not closed:
                raise BowlineError(line, 'This text has no closing " quote. Text looks like "hello".')
            tokens.append(('text', value))
        elif ch == '?' and i + 1 < len(text) and (is_letter(text[i + 1]) or text[i + 1] == '_'):
            # A "?" with a name right against it and no space is a message
            # command: ?send "..." or ?receive "...". A "?" with a space after it
            # still decides, so the space is the whole difference, the same way
            # position tells ">" apart.
            start = i + 1
            i = start
            while i < len(text) and (is_letter_or_digit(text[i]) or text[i] == '_'):
                i += 1
            tokens.append(('message', text[start:i]))
        elif two_chars(text, i) in SYMBOLS:
            tokens.append(('symbol', two_chars(text, i)))
            i += 2
        elif ch in SYMBOLS:
            tokens.append(('symbol', ch))
            i += 1
        else:
            raise BowlineError(line, unknown_character(ch))

    tokens.append(('end', None))  # a marker so the parser knows where to stop
    return tokens


# A whole number stays a whole number (int); a decimal becomes an exact
# (c, e) pair meaning c * 10^e.
def make_number(word):
    if '.' in word:
        dot = word.index('.')
        digits = word[:dot] + word[dot + 1:]
        exponent = -(len(word) - dot - 1)
        return make_decimal(int(digits), exponent)
    return int(word)


# ---------------------------------------------------------------------------
# 1b. EXACT DECIMALS: c * 10^e, with c an int. No floating point, ever.
# ---------------------------------------------------------------------------

class Decimal(object):
    __slots__ = ('c', 'e')

    def __init__(self, c, e):
        self.c = c
        self.e = e


def make_decimal(c, e):
    return Decimal(c, e)


def is_decimal(value):
    return isinstance(value, Decimal)


def to_decimal(value):
    if is_decimal(value):
        return value
    return Decimal(value, 0)


def is_negative(value):
    if is_decimal(value):
        return value.c < 0
    return value < 0


def is_zero(value):
    if is_decimal(value):
        return value.c == 0
    return value == 0


def abs_int(value):
    return -value if value < 0 else value


def digit_string(value):
    return str(abs_int(value))


def pow10(times):
    return 10 ** times


def align(a, b):
    # Line a and b up on the same exponent, the way long addition works on paper.
    e = min(a.e, b.e)
    return (e, a.c * pow10(a.e - e), b.c * pow10(b.e - e))


def dec_add(a, b):
    e, x, y = align(a, b)
    return make_decimal(x + y, e)


def dec_sub(a, b):
    e, x, y = align(a, b)
    return make_decimal(x - y, e)


def dec_mul(a, b):
    return make_decimal(a.c * b.c, a.e + b.e)


# Decimal rounds to PRECISION significant digits and complains only when real
# digits are lost. Dropping zeros off the end is not a loss: 1e250 + 0 keeps
# its value, so Bowline does not complain about it.
def round_to_precision(value):
    digits = digit_string(value.c)
    if len(digits) <= PRECISION:
        return (value, False)
    cut = len(digits) - PRECISION
    kept = int(digits[:PRECISION])
    lost = digits[PRECISION:]
    inexact = any(one in '123456789' for one in lost)
    signed = -kept if value.c < 0 else kept
    return (make_decimal(signed, value.e + cut), inexact)


def greatest_common_divisor(a, b):
    x = abs_int(a)
    y = abs_int(b)
    while y != 0:
        x, y = y, x % y
    return x


# The exact quotient as a decimal, or None when it never ends. A quotient
# ends exactly when, in lowest terms, its denominator is only 2s and 5s.
def exact_quotient(a, b):
    numerator = a.c
    denominator = b.c
    if denominator == 0:
        return None
    if denominator < 0:
        numerator = -numerator
        denominator = -denominator
    divisor = greatest_common_divisor(numerator, denominator)
    if divisor > 1:
        numerator = numerator // divisor
        denominator = denominator // divisor

    twos = 0
    fives = 0
    rest = denominator
    while rest % 2 == 0:
        rest = rest // 2
        twos += 1
    while rest % 5 == 0:
        rest = rest // 5
        fives += 1
    if rest != 1:
        return None  # it goes on forever

    places = max(twos, fives)
    scale_up = (2 ** (places - twos)) * (5 ** (places - fives))
    return make_decimal(numerator * scale_up, a.e - b.e - places)


# Compare two exact numbers: -1, 0 or 1. No floating point here either.
def compare_numbers(left, right):
    e, x, y = align(to_decimal(left), to_decimal(right))
    if x < y:
        return -1
    if x > y:
        return 1
    return 0


# ---------------------------------------------------------------------------
# 1c. THE SHAPE OF THE FILE: which lines open a block and which close one.
#
# This pass only looks at the outside of a line: comments are dropped and the
# inside of text is ignored, so a "{" inside "text" or after a # is not a
# brace. It finds the block structure before anything runs, because an
# unclosed { has to be reported where it was opened, not where the file ends.
# ---------------------------------------------------------------------------

def code_part(text):
    # The line with its comment removed and the inside of every text blanked.
    out = ''
    i = 0
    in_text = False
    while i < len(text):
        ch = text[i]
        if in_text:
            if ch == '\\':
                out += '  '
                i += 2
                continue
            if ch == '"':
                in_text = False
            out += ' '
            i += 1
            continue
        if ch == '"':
            in_text = True
            out += ' '
            i += 1
            continue
        if ch == '#':
            break
        out += ch
        i += 1
    return out


def build_tree(lines):
    # A tree of { kind: 'line', line, text } and
    # { kind: 'block', header_line, header, head, children, close_line, else_block }.
    root = {'kind': 'root', 'children': [], 'header_line': 0, 'close_line': 0}
    stack = [root]

    for index, raw in enumerate(lines):
        number = index + 1
        trimmed = code_part(raw).strip()
        if trimmed == '':
            continue
        top = stack[-1]

        if top.get('raw'):
            # Inside @laptop ... @laptopstop nothing is Bowline: every line is a
            # command for the laptop, kept exactly as it was written, braces and
            # sigils and all. Blank lines and comment lines were already skipped.
            if trimmed == LAPTOP_STOP:
                top['close_line'] = number
                stack.pop()
                continue
            if trimmed.split(None, 1)[0] == LAPTOP_MARK:
                raise BowlineError(number, 'This is a second @laptop, and the one on line ' +
                                str(top['header_line']) + ' is still open. Close it with @laptopstop '
                                'first, or write the line as a command if the laptop should run it.')
            top['children'].append({'kind': 'line', 'line': number, 'text': raw})
            continue

        if trimmed == '}':
            if len(stack) == 1:
                raise BowlineError(number, 'This "}" has no "{" to close.')
            top['close_line'] = number
            stack.pop()
            continue

        if trimmed[0] == '}':
            raise BowlineError(number, '"}" has to be on a line by itself, with nothing after it.')

        if trimmed == LAPTOP_MARK:
            # @laptop opens a block of commands for the laptop. It is closed by
            # @laptopstop, not by a }, because what is inside it is not Bowline.
            node = {
                'kind': 'block',
                'header_line': number,
                'header': raw,
                'head': '@',
                'children': [],
                'close_line': 0,
                'else_block': None,
                'depth': len(stack) - 1,
                'raw': True
            }
            top['children'].append(node)
            stack.append(node)
            continue

        if trimmed == LAPTOP_STOP:
            raise BowlineError(number, '@laptopstop has no @laptop to close. Write @laptop on a line of '
                            'its own before the commands, and @laptopstop after them.')
        first_word = trimmed.split(None, 1)[0]
        if first_word in (LAPTOP_MARK, LAPTOP_STOP):
            raise BowlineError(number, 'Write "' + first_word + '" on a line of its own, with nothing '
                            'after it: @laptop above the commands, @laptopstop under them.')

        if trimmed[-1] == '{':
            node = {
                'kind': 'block',
                'header_line': number,
                'header': raw,
                'head': trimmed[0],
                'children': [],
                'close_line': 0,
                'else_block': None,
                'depth': len(stack) - 1
            }
            if trimmed.startswith('if it fails'):
                # "if it fails as problem {" is the failure branch of the @try
                # block right before it, and it is not optional: every @try says
                # what happens when it fails.
                siblings = top['children']
                previous = siblings[-1] if siblings else None
                if (previous is None or previous['kind'] != 'block'
                        or not previous['header'].strip().startswith('@try')
                        or previous['else_block'] is not None):
                    raise BowlineError(number, '"if it fails" goes with the @try block right before it, '
                                    'and there is not one. Write the @try block first, and this line right '
                                    'after its closing }.')
                found = FAIL_NAME.match(trimmed)
                if found is None:
                    raise BowlineError(number, 'After "if it fails" I need "as" and a name for what went '
                                    'wrong, like: if it fails as problem {')
                node['fail_name'] = found.group(1)
                previous['else_block'] = node
                stack.append(node)
                continue

            if trimmed[0] == '!':
                # The otherwise block belongs to the ? block right before it.
                siblings = top['children']
                previous = siblings[-1] if siblings else None
                if (previous is None or previous['kind'] != 'block'
                        or previous['head'] != '?' or previous['else_block'] is not None):
                    raise BowlineError(number, '"!" is the otherwise block, and there is no ? block right '
                                    'before it to go with. Write ? condition { ... } first, then ! { ... }.')
                previous['else_block'] = node
                stack.append(node)
                continue
            top['children'].append(node)
            stack.append(node)
            continue

        top['children'].append({'kind': 'line', 'line': number, 'text': raw})

    if len(stack) > 1:
        open_node = stack[-1]
        if open_node.get('raw'):
            raise BowlineError(open_node['header_line'], 'This @laptop was never closed. Every @laptop needs '
                            '@laptopstop on a line of its own, after the commands it runs.')
        raise BowlineError(open_node['header_line'], 'This "{" was never closed. Every { needs a } on a line '
                        'of its own.')

    return root


# ---------------------------------------------------------------------------
# 2. THE PARSER: reads the tokens in order and builds a small tree.
#
#   statement  := '~' NAME ':' TYPE '=' expression      declare
#               | NAME '=' expression                   change
#               | '>' expression                        show
#               | '@' BUILTIN ...                       call the machine
#               | '?' expression '{'                    decide
#               | '!' '{'                               otherwise
#               | '*' expression '{'                    repeat (a count, or a loop)
#               | '^' NAME '(' params ')' ':' TYPE '{'  define a command
#               | '<' expression                        give a value back
#               | NAME '(' args ')'                     call a command
#   expression := logic_or
#   logic_or   := logic_and ('||' logic_and)*
#   logic_and  := comparison ('&&' comparison)*
#   comparison := additive (('=='|'!='|'<'|'>'|'<='|'>=') additive)*
#   additive   := term (('+' | '-') term)*
#   term       := unary (('*' | '/') unary)*
#   unary      := ('-' | '!') unary | primary
#   primary    := NUMBER | TEXT | NAME | NAME '(' args ')' | '@read' primary | '(' expression ')'
#
# '*' and '/' sit deeper than '+' and '-', so they happen first. Comparisons
# sit above arithmetic, so "a + 1 > b" compares a + 1 with b. && sits above
# ||, so "a && b || c" is "(a && b) || c".
# ---------------------------------------------------------------------------

COMPARISONS = ['==', '!=', '<', '>', '<=', '>=']

# The line that goes with a @try: "if it fails as problem {".
FAIL_NAME = re.compile(r'^if\s+it\s+fails\s+as\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{$')

BLOCK_TAIL = ('The "{" that opens a block has to be the last thing on its line. '
              'Start the block on the next line, and close it with } on a line of its own.')


class Parser(object):
    def __init__(self, tokens, line):
        self.tokens = tokens
        self.pos = 0
        self.line = line

    def peek(self, ahead=0):
        i = self.pos + ahead
        if i < len(self.tokens):
            return self.tokens[i]
        return ('end', None)

    def take(self):
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def take_symbol(self, symbol):
        token = self.peek()
        if token[0] == 'symbol' and token[1] == symbol:
            self.pos += 1
            return True
        return False

    def is_symbol(self, symbol):
        token = self.peek()
        return token[0] == 'symbol' and token[1] == symbol

    def at_end(self):
        return self.peek()[0] == 'end'

    def expect_end(self):
        if self.at_end():
            return
        extra = self.peek()
        if extra[0] == 'symbol' and extra[1] == ')':
            raise BowlineError(self.line, 'This ")" has no "(" to go with it.')
        if extra[0] == 'symbol' and extra[1] == '}':
            raise BowlineError(self.line, '"}" has to be on a line by itself, with nothing after it.')
        shown = show(extra[1]) if extra[0] == 'number' else str(extra[1])
        raise BowlineError(self.line, 'I got confused near "' + shown + '". Maybe an operator is missing?')

    def parse_statement(self):
        # Return one statement tree, or None for a blank or comment-only line.
        head = self.peek()
        kind = head[0]
        value = head[1]

        if kind == 'end':
            return None

        if kind == 'message':
            return self.message_command(value)

        if kind == 'symbol':
            if value == '~':
                return self.declaration()
            if value == '>':
                return self.show()
            if value == '@':
                return self.machine()
            if value == '?':
                return self.decide()
            if value == '!':
                return self.otherwise()
            if value == '*':
                return self.repeat()
            if value == '^':
                return self.command()
            if value == '<':
                return self.give()
            if value == '%':
                return self.each()
            if value == '&':
                return self.route()
            if value == '=':
                raise BowlineError(self.line, 'A line can\'t start with "=". To change a variable, write its '
                                'name first, like: age = 14')
            if value == '{':
                raise BowlineError(self.line, 'A "{" belongs at the end of the line that starts a block: '
                                '? condition {, ! {, * times { or ^ name(...) : type {')
            if value == '}':
                raise BowlineError(self.line, 'This "}" has no "{" to close.')

        if kind == 'name':
            name = value
            nxt = self.peek(1)
            if nxt[0] == 'symbol' and nxt[1] == '=':
                self.take()
                self.take()
                if self.at_end():
                    raise BowlineError(self.line, 'After "' + name + ' =" I need a value, like: ' + name + ' = 5')
                return ['set', name, self.expression()]
            if nxt[0] == 'symbol' and nxt[1] == '(':
                return self.call_statement()
            if nxt[0] == 'end':
                raise BowlineError(self.line, 'The name "' + name + '" on its own does nothing. Did you mean > ' +
                                name + ' ? To call a command, write ' + name + '( ).')
            raise BowlineError(self.line, 'I don\'t know the command "' + name + '". A line starts with ~ to '
                            'declare a variable, > to show a value, @ to call the machine, ? to decide, '
                            '* to repeat, ^ to define a command, < to give a value back, % to walk '
                            'through a list, & to answer an address, or a name and "=" like age = 14.')

        raise BowlineError(self.line, 'A line has to start with ~ to declare a variable, > to show a '
                        'value, @ to call the machine, ? to decide, * to repeat, ^ to define a '
                        'command, < to give a value back, % to walk through a list, & to answer an '
                        'address, or a name and "=" like age = 14.')

    def reserved(self, name):
        # A name Bowline already uses can't be declared again, and neither can
        # the name of a command that comes with Bowline.
        if name is None:
            return None
        if name in KEYWORDS:
            return '"' + name + '" is a word Bowline uses itself, so it can\'t be a name here.'
        if name in BUILTIN_COMMANDS:
            return '"' + name + '" is a command Bowline comes with, so it can\'t be a name here.'
        return None

    def each(self):
        # % note in notes {          or          % number, note in notes {
        self.take()  # the %
        first = self.peek()
        if first[0] != 'name':
            raise BowlineError(self.line, 'After "%" I need the name it gives you each time, like: '
                            '% note in notes {')
        self.take()
        index_name = None
        name = first[1]
        if self.take_symbol(','):
            second = self.peek()
            if second[0] != 'name':
                raise BowlineError(self.line, 'After "% ' + name + ', " I need the second name, like: '
                                '% number, note in notes {')
            self.take()
            index_name = name
            name = second[1]
        for one in (index_name, name):
            problem = self.reserved(one)
            if problem is not None:
                raise BowlineError(self.line, problem)
        word = self.peek()
        if word[0] != 'name' or word[1] != 'in':
            raise BowlineError(self.line, 'After the name in a "%" line I need "in" and the list, map or '
                            'text to walk through, like: % note in notes {')
        self.take()
        if self.at_end():
            raise BowlineError(self.line, 'After "in" I need the list, map or text to walk through, '
                            'like: % note in notes {')
        collection = self.expression()
        if not self.take_symbol('{'):
            raise BowlineError(self.line, 'After the collection in a "%" line I need "{" and then the '
                            'block, like: % note in notes { ... }')
        if not self.at_end():
            raise BowlineError(self.line, BLOCK_TAIL)
        return ['each', index_name, name, collection, self.line]

    def route(self):
        # & "GET" "/notes" (request : map) {
        self.take()  # the &
        method_token = self.peek()
        if method_token[0] != 'text':
            raise BowlineError(self.line, 'After "&" I need the method in quotes, like: & "GET" "/notes" '
                            '(request : map) {')
        method = method_token[1]
        self.take()
        if method not in METHODS:
            raise BowlineError(self.line, 'I don\'t know the method "' + method + '". A route answers GET, '
                            'POST, PUT, PATCH, DELETE, HEAD or OPTIONS, written in capitals.')
        path_token = self.peek()
        if path_token[0] != 'text':
            raise BowlineError(self.line, 'After & "' + method + '" I need the path in quotes, like: '
                            '& "GET" "/notes" (request : map) {')
        path_text = path_token[1]
        self.take()
        if not path_text.startswith('/'):
            raise BowlineError(self.line, 'A route path starts with "/", like "/notes". "' + path_text +
                            '" does not.')
        param = None
        if self.take_symbol('('):
            first = self.peek()
            if first[0] != 'name':
                raise BowlineError(self.line, 'In "& ' + method + ' ' + path_text + '(" I need the name the '
                                'request comes in as, like: (request : map)')
            param = first[1]
            problem = self.reserved(param)
            if problem is not None:
                raise BowlineError(self.line, problem)
            self.take()
            if not self.take_symbol(':'):
                raise BowlineError(self.line, 'After the name "' + param + '" I need ":" and : map, because a '
                                'route is given the request as a map.')
            type_token = self.peek()
            if type_token[0] != 'name' or type_token[1] != 'map':
                raise BowlineError(self.line, 'A route is given the request as a map, so its name has to be '
                                ': map.')
            self.take()
            if not self.take_symbol(')'):
                raise BowlineError(self.line, 'I need a ")" to close the "(" in "& ' + method + ' ' +
                                path_text + '".')
        if not self.take_symbol('{'):
            raise BowlineError(self.line, 'After & "' + method + '" "' + path_text + '" I need "{" and then '
                            'the block, like: & "GET" "/notes" (request : map) { ... }')
        if not self.at_end():
            raise BowlineError(self.line, BLOCK_TAIL)
        return ['route', method, path_text, param, self.line]

    def call_statement(self):
        # A line that is just a call, like greet("Sofa", 13).
        line = self.line
        node = self.expression()
        if node[0] != 'call':
            raise BowlineError(line, 'This line works out a value and then drops it. Keep it with ~, show it '
                            'with >, or call a command with ( ).')
        return ['drop', node]

    def show(self):
        self.take()  # the >
        if self.at_end():
            raise BowlineError(self.line, '">" needs something to show, like: > 5 + 5')
        return ['out', self.expression()]

    def give(self):
        self.take()  # the <
        if self.at_end():
            raise BowlineError(self.line, 'After "<" I need the value to give back, like: < n * 2')
        return ['return', self.expression()]

    def message_command(self, word):
        # ?send "meet me at seven", ?receive "bl1-...", and the same with a
        # password as a second piece in quotes. The "?" is against the name:
        # that is what makes this a message line and not a ? line that decides.
        if word != 'send' and word != 'receive':
            raise BowlineError(self.line, 'I don\'t know a message command "?' + word + '". I know ?send '
                            'and ?receive. If you meant to decide, put a space after the ?, like: ? x > 1 {')
        self.take()  # the ?send or ?receive
        if self.at_end():
            if word == 'send':
                raise BowlineError(self.line, '?send needs the message in quotes, like: ?send "meet me at '
                                'seven"')
            raise BowlineError(self.line, '?receive needs the code in quotes, like the one ?send prints')
        first = self.expression()
        if self.at_end():
            return [word, first]
        return [word, first, self.expression()]

    def decide(self):
        self.take()  # the ?
        if self.at_end():
            raise BowlineError(self.line, 'After "?" I need a condition, like: ? age > 12 {')
        condition = self.expression()
        if not self.take_symbol('{'):
            raise BowlineError(self.line, 'After the ? condition I need "{" and then the block, like: '
                            '? age > 12 { ... }')
        if not self.at_end():
            raise BowlineError(self.line, BLOCK_TAIL)
        return ['if', condition]

    def otherwise(self):
        self.take()  # the !
        if not self.take_symbol('{'):
            raise BowlineError(self.line, 'After "!" I need "{" because it opens the otherwise block, '
                            'like: ! { ... }')
        if not self.at_end():
            raise BowlineError(self.line, BLOCK_TAIL)
        return ['else']

    def repeat(self):
        self.take()  # the *
        if self.at_end():
            raise BowlineError(self.line, 'After "*" I need how many times to repeat, like: * 3 {')
        count = self.expression()
        if not self.take_symbol('{'):
            raise BowlineError(self.line, 'After the repeat count I need "{" and then the block, like: '
                            '* 3 { ... }')
        if not self.at_end():
            raise BowlineError(self.line, BLOCK_TAIL)
        return ['repeat', count]

    def command(self):
        self.take()  # the ^
        target = self.peek()
        if target[0] != 'name':
            raise BowlineError(self.line, 'After "^" I need the name of the command, like: '
                            '^ double(n : number) : number {')
        name = target[1]
        problem = self.reserved(name)
        if problem is not None:
            raise BowlineError(self.line, problem.replace('a name here.', 'the name of a command.'))
        self.take()
        if not self.take_symbol('('):
            raise BowlineError(self.line, 'After "^ ' + name + '" I need "(" and the parameters, like: ^ ' +
                            name + '(n : number) : number {')
        params = []
        if not self.is_symbol(')'):
            while True:
                param = self.peek()
                if param[0] != 'name':
                    raise BowlineError(self.line, 'In "^ ' + name + '(" the parameters look like a : text, '
                                    'b : number, and I need a name here.')
                param_name = param[1]
                problem = self.reserved(param_name)
                if problem is not None:
                    raise BowlineError(self.line, problem.replace('a name here.', 'a parameter name.'))
                self.take()
                if not self.take_symbol(':'):
                    raise BowlineError(self.line, 'After the parameter "' + param_name + '" I need ":" and its '
                                    'type, like: ' + param_name + ' : number')
                type_token = self.peek()
                if type_token[0] != 'name':
                    raise BowlineError(self.line, 'After "' + param_name + ' :" I need a type: text, number, list or map.')
                if type_token[1] not in TYPES:
                    raise BowlineError(self.line, 'I only know four types: text, number, list and map. "' + type_token[1] +
                                    '" is not one of them.')
                self.take()
                for one in params:
                    if one[0] == param_name:
                        raise BowlineError(self.line, 'The parameter "' + param_name + '" is listed twice.')
                default = None
                if self.take_symbol('='):
                    if self.at_end():
                        raise BowlineError(self.line, 'After "=" in "' + param_name + '" I need the value '
                                        'to use when it is not given, like: ' + param_name + ' : number = 10')
                    default = self.expression()
                if default is None:
                    for earlier in params:
                        if earlier[2] is not None:
                            raise BowlineError(self.line, 'The parameter "' + param_name + '" has no '
                                            'default, and "' + earlier[0] + '" before it does. Once a '
                                            'parameter has a default, every parameter after it needs one too.')
                params.append((param_name, type_token[1], default))
                if self.take_symbol(','):
                    continue
                break
        if not self.take_symbol(')'):
            raise BowlineError(self.line, 'I need a ")" to close the "(" in "^ ' + name + '".')
        if not self.take_symbol(':'):
            raise BowlineError(self.line, 'After "^ ' + name + '(...)" I need ":" and the type it gives '
                            'back, like: : text')
        ret_token = self.peek()
        if ret_token[0] != 'name':
            raise BowlineError(self.line, 'After "^ ' + name + '(...) :" I need the type it gives back: '
                            'text, number, list or map.')
        if ret_token[1] not in TYPES:
            raise BowlineError(self.line, 'I only know four types: text, number, list and map. "' + ret_token[1] +
                            '" is not one of them.')
        self.take()
        if not self.take_symbol('{'):
            raise BowlineError(self.line, 'After "^ ' + name + '(...) : ' + ret_token[1] + '" I need "{" and '
                            'then the body, like: ^ ' + name + '(n : number) : number {')
        if not self.at_end():
            raise BowlineError(self.line, BLOCK_TAIL)
        return ['func', name, params, ret_token[1]]

    def declaration(self):
        # ~ name : text = "Sofa"
        self.take()  # the ~
        target = self.peek()
        if target[0] != 'name':
            raise BowlineError(self.line, 'After "~" I need a name, like: ~ name : text = "Sofa"')
        name = target[1]
        problem = self.reserved(name)
        if problem is not None:
            raise BowlineError(self.line, problem.replace('a name here.', 'the name of a variable.'))
        self.take()
        if not self.take_symbol(':'):
            raise BowlineError(self.line, 'After "~ ' + name + '" I need ":" and a type, like: ~ ' + name +
                            ' : number = 5')
        type_token = self.peek()
        if type_token[0] != 'name':
            raise BowlineError(self.line, 'After "~ ' + name + ' :" I need a type: text, number, list or map.')
        type_name = type_token[1]
        if type_name not in TYPES:
            raise BowlineError(self.line, 'I only know four types: text, number, list and map. "' + type_name +
                            '" is not one of them.')
        self.take()
        if not self.take_symbol('='):
            example = '"Sofa"' if type_name == 'text' else '13'
            raise BowlineError(self.line, 'After "~ ' + name + ' : ' + type_name + '" I need "=" and a value, '
                            'like: ~ ' + name + ' : ' + type_name + ' = ' + example)
        if self.at_end():
            example = '"Sofa"' if type_name == 'text' else '13'
            raise BowlineError(self.line, 'After "~ ' + name + ' : ' + type_name + ' =" I need a value, like: ~ ' +
                            name + ' : ' + type_name + ' = ' + example)
        return ['decl', name, type_name, self.expression()]

    def machine(self):
        # @run "echo hi", @write "note.txt" "hello", @wait 2, @serve 8080 "site" ...
        self.take()  # the @
        target = self.peek()
        if target[0] != 'name':
            raise BowlineError(self.line, 'After "@" I need a machine command, like: @run "echo hi"')
        word = target[1]
        self.take()
        if word == 'watch':
            return self.watch_body()
        if word in ('laptop', 'laptopstop'):
            raise BowlineError(self.line, '@' + word + ' goes on a line of its own, and it is read before '
                            'anything else on its line: @laptop above the commands, @laptopstop under them.')
        if word == 'trust' or word == 'ask':
            raise BowlineError(self.line, ASK_FROM_PERSON)
        if word == 'send' or word == 'receive':
            raise BowlineError(self.line, 'The message commands start with "?", not "@". Write ?' + word +
                            ' "' + ('meet me at seven' if word == 'send' else 'the code') + '", with the '
                            '"?" right against the name.')

        if word not in BUILTINS:
            raise BowlineError(self.line, 'I don\'t know the machine command "@' + word + '". I know @run, '
                            '@write, @read, @lines, @open, @wait, @serve, @get, @post, @use, @canvas, '
                            '@secret, @listen and @answer.')

        if word == 'read':
            raise BowlineError(self.line, '@read gives back text, so put it somewhere, like: ~ note : text = '
                            '@read "note.txt"')

        if word == 'lines':
            raise BowlineError(self.line, '@lines gives back a list of lines, so put it somewhere, like: '
                            '~ lines : list = @lines "note.txt"')

        if word == 'get':
            raise BowlineError(self.line, '@get gives back the answer, so put it somewhere, like: ~ res : '
                            'map = @get "https://example.com"')

        if word == 'post':
            raise BowlineError(self.line, '@post gives back the answer, so put it somewhere, like: ~ res : '
                            'map = @post "https://example.com" "application/json" tojson(person)')

        if word == 'log':
            if self.at_end():
                raise BowlineError(self.line, '@log needs a file name and the line to write, like: '
                                '@log "bot.log" "started"')
            target = self.primary()
            if self.at_end():
                raise BowlineError(self.line, '@log needs the line to write too, like: @log "bot.log" '
                                '"started"')
            return ['log', target, self.expression(), self.line]

        if word == 'env':
            if self.at_end():
                raise BowlineError(self.line, '@env needs the name of an environment variable, like: '
                                '~ home : text = @env "HOME"')
            name = self.primary()
            fallback = None
            if not self.at_end():
                fallback = self.expression()
            return ['env', name, fallback, self.line]

        if word == 'doc':
            if self.at_end():
                return ['doc', None, None, self.line]
            target = self.peek()
            if target[0] != 'name':
                raise BowlineError(self.line, 'After "@doc" I need the name of a command, like: @doc '
                                'double "doubles a number"')
            name = target[1]
            self.take()
            if self.at_end():
                return ['doc', name, None, self.line]
            return ['doc', name, self.expression(), self.line]

        if word == 'trace':
            if not self.take_symbol('{'):
                raise BowlineError(self.line, 'After "@trace" I need "{" and the lines to trace, like: '
                                '@trace { ... }')
            if not self.at_end():
                raise BowlineError(self.line, BLOCK_TAIL)
            return ['trace', self.line]

        if word == 'test':
            if not self.at_end():
                raise BowlineError(self.line, '@test runs the tests on a line of its own, with nothing '
                                'after it: @test')
            return ['test', self.line]

        if word == 'retry':
            if self.at_end():
                raise BowlineError(self.line, '@retry needs how many tries, like: @retry 3 times waiting 2 {')
            times = self.expression()
            named = self.peek()
            if named[0] != 'name' or named[1] != 'times':
                raise BowlineError(self.line, 'After the number in "@retry" I need the word "times", like: '
                                '@retry 3 times waiting 2 {')
            self.take()
            self.take_symbol(',')
            named = self.peek()
            if named[0] != 'name' or named[1] != 'waiting':
                raise BowlineError(self.line, 'After "times" I need "waiting" and the seconds between '
                                'tries, like: @retry 3 times waiting 2 {')
            self.take()
            if self.at_end():
                raise BowlineError(self.line, 'After "waiting" I need a number of seconds, like: '
                                '@retry 3 times waiting 2 {')
            wait = self.expression()
            spare = self.peek()
            if spare[0] == 'name' and spare[1] in ('second', 'seconds'):
                self.take()
            if not self.take_symbol('{'):
                raise BowlineError(self.line, 'A retry needs "{" at the end of its line, and "}" after the '
                                'lines to try.')
            if not self.at_end():
                raise BowlineError(self.line, BLOCK_TAIL)
            return ['retry', times, wait, self.line]

        if word == 'every':
            if self.at_end():
                raise BowlineError(self.line, '@every needs a number of seconds, like: @every 30 seconds {')
            seconds = self.expression()
            spare = self.peek()
            if spare[0] == 'name' and spare[1] in ('second', 'seconds'):
                self.take()
            if not self.take_symbol('{'):
                raise BowlineError(self.line, 'Every needs "{" at the end of its line, and "}" after the '
                                'lines to run.')
            if not self.at_end():
                raise BowlineError(self.line, BLOCK_TAIL)
            return ['every', seconds, self.line]

        if word == 'cron':
            if self.at_end():
                raise BowlineError(self.line, '@cron needs the five fields in quotes, like: '
                                '@cron "*/5 * * * *" {')
            schedule = self.expression()
            if not self.take_symbol('{'):
                raise BowlineError(self.line, 'A cron needs "{" at the end of its line, and "}" after the '
                                'lines to run.')
            if not self.at_end():
                raise BowlineError(self.line, BLOCK_TAIL)
            return ['cron', schedule, self.line]

        if word == 'queue':
            if self.at_end():
                raise BowlineError(self.line, '@queue needs the name of a folder in quotes, like: '
                                '@queue "jobs" as job { or @queue "jobs" add "hello"')
            folder = self.expression()
            action = self.peek()
            if action[0] != 'name':
                raise BowlineError(self.line, 'After the queue folder I need "add" and the text, or "as" '
                                'and a name: @queue "jobs" add "hello", or @queue "jobs" as job {')
            if action[1] == 'add':
                self.take()
                if self.at_end():
                    raise BowlineError(self.line, '@queue add needs the text to put in the queue, like: '
                                    '@queue "jobs" add "hello"')
                return ['queue', folder, 'add', self.expression(), self.line]
            if action[1] == 'as':
                self.take()
                named = self.peek()
                if named[0] != 'name':
                    raise BowlineError(self.line, 'After "as" I need a name for what comes out of the '
                                    'queue, like: @queue "jobs" as job {')
                name = named[1]
                problem = self.reserved(name)
                if problem is not None:
                    raise BowlineError(self.line, problem.replace('a name here.', 'the name of a queue item.'))
                self.take()
                if not self.take_symbol('{'):
                    raise BowlineError(self.line, 'A queue needs "{" at the end of its line, and "}" after '
                                    'the lines that work on each item.')
                if not self.at_end():
                    raise BowlineError(self.line, BLOCK_TAIL)
                return ['queue', folder, 'as', name, self.line]
            raise BowlineError(self.line, 'After the queue folder I need "add" or "as", and "' + action[1] +
                            '" is neither.')

        if word == 'try':
            if not self.take_symbol('{'):
                raise BowlineError(self.line, 'After "@try" I need "{" and the lines to try. The lines '
                                'for when one of them fails come after the closing }, like: @try { ... } '
                                'then on the next line: if it fails as problem { ... }')
            if not self.at_end():
                raise BowlineError(self.line, BLOCK_TAIL)
            return ['try', self.line]

        if word == 'secret':
            raise BowlineError(self.line, '@secret gives back the token, so put it somewhere, like: '
                            '~ key : secret = @secret "tg.key"')

        if word == 'listen':
            raise BowlineError(self.line, '@listen gives back a list of messages, so put it somewhere, like: '
                            '~ messages : list = @listen bot')

        if word == 'answer':
            # On its own line it still sends; the answer is there when the line
            # is put into a variable instead.
            connector = self.primary()
            if self.at_end():
                raise BowlineError(self.line, '@answer needs the message to answer, the way @listen gave it')
            message = self.primary()
            if self.at_end():
                raise BowlineError(self.line, '@answer needs the words to send, in quotes')
            return ['answer', connector, message, self.expression(), self.line]

        if word == 'use':
            if self.at_end():
                raise BowlineError(self.line, '@use needs a file name in quotes, like: @use "lib.bow"')
            return ['use', self.expression()]

        if self.at_end():
            examples = {
                'run': '@run needs a command in quotes, like: @run "echo hi"',
                'open': '@open needs a name in quotes, like: @open "note.txt"',
                'wait': '@wait needs a number of seconds, like: @wait 2',
                'write': '@write needs a file name and the text, like: @write "note.txt" "hello"',
                'canvas': '@canvas needs a file name and a list of shapes, like: @canvas "art.html" shapes',
                'serve': '@serve needs a port and a folder, like: @serve 8080 "site"',
                'use': '@use needs a file name in quotes, like: @use "lib.bow"'
            }
            raise BowlineError(self.line, examples[word])

        if word == 'write':
            file_node = self.primary()
            if self.at_end():
                raise BowlineError(self.line, '@write needs the text for the file too, like: @write "note.txt" '
                                '"hello"')
            return ['write', file_node, self.expression()]

        if word == 'canvas':
            file_node = self.primary()
            if self.at_end():
                raise BowlineError(self.line, '@canvas needs a list of shapes after the file name, like: '
                                '@canvas "art.html" shapes')
            return ['canvas', file_node, self.expression()]

        if word == 'serve':
            port = self.expression()
            if self.at_end():
                raise BowlineError(self.line, '@serve needs a folder to serve too, like: @serve 8080 "site"')
            return ['serve', port, self.expression()]

        return [word, self.expression()]

    def watch_body(self):
        # @watch telegram bot as message { ... }
        # @watch file "notes.txt" as change { ... }
        # @watch web "https://example.com/status" as answer every 30 { ... }
        target = self.peek()
        if target[0] != 'name':
            raise BowlineError(self.line, 'After "@watch" I need what to watch: telegram, file or web.')
        what = target[1]
        if what not in WATCH_WORDS:
            raise BowlineError(self.line, 'I can watch telegram, file or web, and "' + what + '" is not '
                            'one of them.')
        self.take()
        if self.at_end():
            raise BowlineError(self.line, 'After "@watch ' + what + '" I need what to watch, like: @watch '
                            + what + (' bot as message {' if what == 'telegram' else
                                      ' "notes.txt" as change {' if what == 'file' else
                                      ' "https://example.com/status" as answer every 30 {'))
        subject = self.expression()
        word = self.peek()
        if word[0] != 'name' or word[1] != 'as':
            raise BowlineError(self.line, 'After what to watch I need "as" and a name for what arrives, '
                            'like: @watch ' + what + ' ... as ' +
                            ('message' if what == 'telegram' else 'change' if what == 'file' else 'answer') +
                            ' {')
        self.take()
        named = self.peek()
        if named[0] != 'name':
            raise BowlineError(self.line, 'After "as" I need a name, like: as message')
        name = named[1]
        problem = self.reserved(name)
        if problem is not None:
            raise BowlineError(self.line, problem.replace('a name here.', 'the name of what arrives.'))
        self.take()
        every = None
        ahead = self.peek()
        if ahead[0] == 'name' and ahead[1] == 'every':
            self.take()
            if self.at_end():
                raise BowlineError(self.line, 'After "every" I need a number of seconds, like: every 30')
            every = self.expression()
        if not self.take_symbol('{'):
            raise BowlineError(self.line, 'A watch needs "{" at the end of its line, and "}" after the '
                            'lines that run each time.')
        if not self.at_end():
            raise BowlineError(self.line, BLOCK_TAIL)
        return ['watch', what, subject, name, every, self.line]

    def expression(self):
        return self.logic_or()

    def logic_or(self):
        node = self.logic_and()
        while True:
            if self.take_symbol('||'):
                node = ['bool', '||', node, self.logic_and(), self.line]
            else:
                return node

    def logic_and(self):
        node = self.comparison()
        while True:
            if self.take_symbol('&&'):
                node = ['bool', '&&', node, self.comparison(), self.line]
            else:
                return node

    def comparison(self):
        node = self.additive()
        while True:
            token = self.peek()
            if token[0] == 'symbol' and token[1] in COMPARISONS:
                op = self.take()[1]
                node = ['compare', op, node, self.additive(), self.line]
            else:
                return node

    def additive(self):
        node = self.term()
        while True:
            token = self.peek()
            if token[0] == 'symbol' and (token[1] == '+' or token[1] == '-'):
                op = self.take()[1]
                node = ['bin', op, node, self.term(), self.line]
            else:
                return node

    def term(self):
        node = self.unary()
        while True:
            token = self.peek()
            if token[0] == 'symbol' and (token[1] == '*' or token[1] == '/'):
                op = self.take()[1]
                node = ['bin', op, node, self.unary(), self.line]
            else:
                return node

    def unary(self):
        if self.take_symbol('-'):
            return ['neg', self.unary(), self.line]
        if self.take_symbol('!'):
            return ['not', self.unary(), self.line]
        return self.primary()

    def primary(self):
        head = self.peek()
        kind = head[0]
        value = head[1]

        if kind == 'number' or kind == 'text':
            self.take()
            return [kind, value]

        if kind == 'symbol' and value == '@':
            self.take()
            target = self.peek()
            if target[0] == 'name' and target[1] == 'watch':
                raise BowlineError(self.line, '"@watch" runs the lines under it when something happens, '
                                'so it goes on a line of its own with a block under it, not inside a value.')
            if target[0] == 'name' and target[1] in ('test', 'retry', 'every', 'cron', 'queue', 'trace',
                                                     'log', 'doc'):
                raise BowlineError(self.line, '"@' + target[1] + '" works on lines of its own, with a block '
                                'under it, so it can\'t be used inside a value.')
            if target[0] == 'name' and target[1] == 'try':
                raise BowlineError(self.line, '"@try" runs a block of lines and catches what goes wrong '
                                'in it, so it goes on a line of its own, not inside a value.')
            if target[0] == 'name' and target[1] == 'env':
                self.take()
                if self.at_end():
                    raise BowlineError(self.line, '@env needs the name of an environment variable, like: '
                                    '~ home : text = @env "HOME"')
                name = self.primary()
                fallback = None
                if not self.at_end():
                    fallback = self.expression()
                return ['env', name, fallback, self.line]
            if target[0] == 'name' and target[1] == 'read':
                self.take()
                if self.at_end():
                    raise BowlineError(self.line, '@read needs a file name, like: ~ note : text = @read "note.txt"')
                return ['read', self.primary(), self.line]
            if target[0] == 'name' and target[1] == 'lines':
                self.take()
                if self.at_end():
                    raise BowlineError(self.line, '@lines needs a file name, like: ~ lines : list = '
                                    '@lines "note.txt"')
                return ['lines', self.primary(), self.line]
            if target[0] == 'name' and target[1] == 'secret':
                self.take()
                if self.at_end():
                    raise BowlineError(self.line, '@secret needs the name of the file the token is in, like: '
                                    '~ key : secret = @secret "tg.key"')
                return ['secret', self.primary(), self.line]
            if target[0] == 'name' and target[1] == 'listen':
                self.take()
                if self.at_end():
                    raise BowlineError(self.line, '@listen needs the connector, like: ~ messages : list = '
                                    '@listen bot')
                return ['listen', self.primary(), self.line]
            if target[0] == 'name' and target[1] == 'answer':
                self.take()
                if self.at_end():
                    raise BowlineError(self.line, '@answer needs the connector first, like: @answer bot '
                                    'message "hello back"')
                connector = self.primary()
                if self.at_end():
                    raise BowlineError(self.line, '@answer needs the message to answer, the way @listen gave it')
                message = self.primary()
                if self.at_end():
                    raise BowlineError(self.line, '@answer needs the words to send, in quotes')
                return ['answer', connector, message, self.expression(), self.line]
            if target[0] == 'name' and target[1] == 'get':
                self.take()
                if self.at_end():
                    raise BowlineError(self.line, '@get needs a URL in quotes, like: ~ res : map = '
                                    '@get "https://example.com"')
                parts = [self.primary()]
                if not self.at_end():
                    parts.append(self.primary())
                    if not self.at_end():
                        parts.append(self.expression())
                return ['get', parts, self.line]
            if target[0] == 'name' and target[1] == 'post':
                self.take()
                if self.at_end():
                    raise BowlineError(self.line, '@post needs a URL in quotes, like: ~ res : map = '
                                    '@post "https://example.com" "application/json" tojson(person)')
                parts = [self.primary()]
                if self.at_end():
                    raise BowlineError(self.line, '@post needs the content type in quotes next, like: '
                                    '"application/json", or the path when a connector comes first')
                parts.append(self.primary())
                if not self.at_end():
                    parts.append(self.expression())
                return ['post', parts, self.line]
            if target[0] == 'name' and (target[1] == 'trust' or target[1] == 'ask'):
                raise BowlineError(self.line, ASK_FROM_PERSON)
            if target[0] == 'name' and target[1] in BUILTINS:
                raise BowlineError(self.line, 'Only @read, @lines, @get and @post give back a value. @' +
                                target[1] + ' works on its own line, because it changes the computer and '
                                'asks first.')
            raise BowlineError(self.line, 'After "@" I need a machine command, like: @read "note.txt"')

        if kind == 'message':
            raise BowlineError(self.line, '"?' + value + '" prints what it makes on a line of its own, so '
                            'it can\'t be used inside a value.')

        if kind == 'symbol' and value == '~':
            raise BowlineError(self.line, '"~" starts a line, where it declares a variable. It can\'t be used '
                            'in the middle of a value.')

        if kind == 'name' and value in ('true', 'false'):
            self.take()
            return ['truth', value == 'true']

        if kind == 'name':
            ahead = self.peek(1)
            if value in BUILTIN_COMMANDS and ahead[0] == 'symbol' and ahead[1] == '(':
                self.take()
                self.take()
                args = []
                if not self.is_symbol(')'):
                    while True:
                        args.append(self.expression())
                        if self.take_symbol(','):
                            continue
                        break
                if not self.take_symbol(')'):
                    raise BowlineError(self.line, 'I need a ")" to close the "(" after "' + value + '".')
                return ['builtin', value, args, self.line]
            if value in KEYWORDS or value in BUILTIN_COMMANDS:
                if value in KEYWORDS:
                    because = ' is a word Bowline uses itself'
                else:
                    because = ' is a command Bowline comes with'
                raise BowlineError(self.line, '"' + value + '"' + because + ', so it can\'t be used '
                                'as a value here.')
            self.take()
            if self.take_symbol('('):
                args = []
                if not self.is_symbol(')'):
                    while True:
                        args.append(self.expression())
                        if self.take_symbol(','):
                            continue
                        break
                if not self.take_symbol(')'):
                    raise BowlineError(self.line, 'I need a ")" to close the "(" after "' + value + '".')
                return ['call', value, args, self.line]
            return ['name', value, self.line]

        if self.take_symbol('('):
            node = self.expression()
            if not self.take_symbol(')'):
                raise BowlineError(self.line, 'I need a ")" to close the "(" from earlier on this line.')
            return node

        if kind == 'symbol' and value == ')':
            raise BowlineError(self.line, 'This ")" has no "(" to go with it.')

        if kind == 'symbol' and value == '%':
            raise BowlineError(self.line, '"%" starts a line, where it walks through a list, a map or text '
                            'one thing at a time. It can\'t be used inside a value.')

        if kind == 'symbol' and value == '&':
            raise BowlineError(self.line, '"&" starts a line, where it answers one address on the server. '
                            'It can\'t be used inside a value.')

        if kind == 'symbol' and value == ':':
            raise BowlineError(self.line, '":" only belongs after a name in a declaration, like: ~ age : '
                            'number = 13')

        if kind == 'symbol' and value == ',':
            raise BowlineError(self.line, '"," only belongs between arguments in a call, like: '
                            'greet("Sofa", 13)')

        if kind == 'end':
            raise BowlineError(self.line, 'The line stopped too early. I need a value here.')

        raise BowlineError(self.line, 'I can\'t start with "' + str(value) + '" here.')


# ---------------------------------------------------------------------------
# 3. THE EVALUATOR: walks the tree and works out the value.
#    Variables live in scopes: a function has its own, every block has its own,
#    and a name is looked for from the inside out. A value is an int (whole
#    number), a Decimal, a str (text), or True/False (a condition).
#    A condition is not a value you can keep or show: it belongs in a ? line.
# ---------------------------------------------------------------------------

def value_type(value):
    if isinstance(value, Secret):
        return 'secret'
    if isinstance(value, Connector):
        return 'connector'
    if isinstance(value, str):
        return 'text'
    if isinstance(value, bool):
        return 'truth'
    if isinstance(value, list):
        return 'list'
    if isinstance(value, dict):
        return 'map'
    return 'number'


# A list and a map are the two collections, and they are different things: one
# is in order and asks with a number, the other is by key and asks with text.
def is_collection(value):
    return isinstance(value, list) or isinstance(value, dict)


def is_condition(value):
    return isinstance(value, bool)


# How a value looks when printed: text bare, numbers with every digit, and a
# list or a map as its JSON text. One shape for both, so > and @write need no
# special case, and what you see is what tojson gives you.
def show(value):
    if isinstance(value, Secret) or isinstance(value, Connector):
        return value.stand_in()
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if is_collection(value):
        return json_text(value)
    return show_number(value)


# A number with every digit, and no trailing zeros after a decimal point.
def show_number(value):
    if isinstance(value, int):
        return str(value)
    if value.c == 0:
        return '0'
    digits = digit_string(value.c)
    sign = '-' if value.c < 0 else ''
    if value.e >= 0:
        text = digits + '0' * value.e
    else:
        point = len(digits) + value.e
        if point > 0:
            text = digits[:point] + '.' + digits[point:]
        else:
            text = '0.' + '0' * (-point) + digits
    if '.' in text:
        text = text.rstrip('0').rstrip('.')
    return sign + text


# ---------------------------------------------------------------------------
# 1d. JSON: the text form of a value.
#
# tojson writes a value as JSON, and fromjson reads JSON back into a value.
# Both interpreters write the same characters and refuse the same text, so the
# messages below are the whole contract: a broken piece of JSON says where it
# went wrong in characters, counted from 1.
#
# JSON true and false are Bowline's true and false, which have their own type:
# truth. JSON null has no Bowline value at all, and guessing a stand-in (a zero,
# an empty text) would be exactly the silent coercion Bowline refuses, so
# fromjson stops and says where it found one instead.
# ---------------------------------------------------------------------------

JSON_ESCAPES = {'"': '\\"', '\\': '\\\\', '\n': '\\n', '\r': '\\r',
                '\t': '\\t', '\b': '\\b', '\f': '\\f'}

JSON_MAX_DEPTH = 100
JSON_MAX_DIGITS = 1000


def json_text(value):
    out = []
    write_json(value, out)
    return ''.join(out)


def json_quoted(text):
    out = ['"']
    for ch in text:
        if ch in JSON_ESCAPES:
            out.append(JSON_ESCAPES[ch])
        elif ord(ch) < 0x20:
            out.append('\\u%04x' % ord(ch))
        else:
            out.append(ch)
    out.append('"')
    return ''.join(out)


def write_json(value, out):
    if isinstance(value, Secret) or isinstance(value, Connector):
        raise JsonProblem('a secret or a connector can\'t be written out')
    if isinstance(value, bool):
        out.append('true' if value else 'false')
        return
    if isinstance(value, str):
        out.append(json_quoted(value))
        return
    if is_collection(value):
        if isinstance(value, list):
            out.append('[')
            for position, one in enumerate(value):
                if position > 0:
                    out.append(', ')
                write_json(one, out)
            out.append(']')
        else:
            out.append('{')
            for position, key in enumerate(value):
                if position > 0:
                    out.append(', ')
                out.append(json_quoted(key))
                out.append(': ')
                write_json(value[key], out)
            out.append('}')
        return
    out.append(show_number(value))


class JsonProblem(Exception):
    # A broken piece of JSON, with the reason in plain words. fromjson turns
    # this into a Bowline error with its line number; the server turns it into
    # a 400 without one.
    def __init__(self, message):
        Exception.__init__(self, message)
        self.message = message


def read_json(text):
    if text[:1] == '\ufeff':
        raise JsonProblem('it starts with a byte order mark, which is not JSON.')
    reader = JsonReader(text)
    reader.skip()
    if reader.i >= len(reader.chars):
        raise JsonProblem('it is empty.')
    value = reader.value(0)
    reader.skip()
    if reader.i < len(reader.chars):
        raise JsonProblem('there is more after the value, starting at character ' +
                          str(reader.i + 1) + '.')
    return value


class JsonReader(object):
    def __init__(self, text):
        # One item per character, so both interpreters count characters the
        # same way even when the text has an emoji in it.
        self.chars = list(text)
        self.i = 0

    def problem(self, message):
        raise JsonProblem(message)

    def found(self):
        if self.i >= len(self.chars):
            return 'the end'
        ch = self.chars[self.i]
        if ch == '\n':
            return 'a new line'
        if ch == ' ':
            return 'a space'
        return '"' + ch + '"'

    def skip(self):
        while self.i < len(self.chars) and self.chars[self.i] in ' \t\r\n':
            self.i += 1

    def value(self, depth):
        self.skip()
        if self.i >= len(self.chars):
            self.problem('it stops before the end.')
        if depth > JSON_MAX_DEPTH:
            self.problem('it is nested more than ' + str(JSON_MAX_DEPTH) + ' deep.')
        ch = self.chars[self.i]
        if ch == '{':
            return self.object(depth)
        if ch == '[':
            return self.array(depth)
        if ch == '"':
            return self.string()
        if ch == '-' or ('0' <= ch <= '9'):
            return self.number()
        start = self.i + 1
        if self.word('true'):
            return True
        if self.word('false'):
            return False
        if self.word('null'):
            self.problem('it has null at character ' + str(start) + '. Bowline has no empty value to '
                         'keep, so a JSON null has nowhere to go.')
        self.problem('at character ' + str(start) + ' I expected a value, and found ' + self.found() + '.')

    def word(self, text):
        if self.chars[self.i:self.i + len(text)] == list(text):
            self.i += len(text)
            return True
        return False

    def object(self, depth):
        self.i += 1  # the {
        result = {}
        self.skip()
        if self.i < len(self.chars) and self.chars[self.i] == '}':
            self.i += 1
            return result
        while True:
            self.skip()
            if self.i >= len(self.chars):
                self.problem('it stops before the end.')
            if self.chars[self.i] != '"':
                self.problem('at character ' + str(self.i + 1) + ' I expected a key in quotes, and '
                             'found ' + self.found() + '.')
            key = self.string()
            if key in result:
                self.problem('the object has "' + key + '" twice.')
            self.skip()
            if self.i >= len(self.chars) or self.chars[self.i] != ':':
                self.problem('after the key "' + key + '" I expected ":", and found ' + self.found() + '.')
            self.i += 1
            result[key] = self.value(depth + 1)
            self.skip()
            if self.i >= len(self.chars):
                self.problem('it stops before the end.')
            ch = self.chars[self.i]
            if ch == ',':
                self.i += 1
                continue
            if ch == '}':
                self.i += 1
                return result
            self.problem('after a value in an object I expected "," or "}", and found ' + self.found() + '.')

    def array(self, depth):
        self.i += 1  # the [
        result = []
        self.skip()
        if self.i < len(self.chars) and self.chars[self.i] == ']':
            self.i += 1
            return result
        while True:
            result.append(self.value(depth + 1))
            self.skip()
            if self.i >= len(self.chars):
                self.problem('it stops before the end.')
            ch = self.chars[self.i]
            if ch == ',':
                self.i += 1
                continue
            if ch == ']':
                self.i += 1
                return result
            self.problem('after a value in a list I expected "," or "]", and found ' + self.found() + '.')

    def string(self):
        self.i += 1  # the opening quote
        out = []
        while True:
            if self.i >= len(self.chars):
                self.problem('a piece of text has no closing quote.')
            ch = self.chars[self.i]
            if ch == '"':
                self.i += 1
                return ''.join(out)
            if ch != '\\':
                if ord(ch) < 0x20:
                    self.problem('a piece of text has a control character in it, which JSON does not '
                                 'allow. Write it as a \\u escape.')
                out.append(ch)
                self.i += 1
                continue
            self.i += 1
            if self.i >= len(self.chars):
                self.problem('a piece of text has no closing quote.')
            esc = self.chars[self.i]
            simple = {'"': '"', '\\': '\\', '/': '/', 'b': '\b', 'f': '\f',
                      'n': '\n', 'r': '\r', 't': '\t'}
            if esc in simple:
                out.append(simple[esc])
                self.i += 1
                continue
            if esc != 'u':
                self.problem('I don\'t know the escape "\\' + esc + '". JSON knows \\" \\\\ \\/ '
                             '\\b \\f \\n \\r \\t and \\u.')
            self.i += 1
            code = self.hex4()
            if 0xD800 <= code <= 0xDBFF:
                if (self.i + 1 < len(self.chars) and self.chars[self.i] == '\\'
                        and self.chars[self.i + 1] == 'u'):
                    self.i += 2
                    low = self.hex4()
                    if not 0xDC00 <= low <= 0xDFFF:
                        self.problem('a \\u escape that starts a pair needs a second one right after it.')
                    out.append(chr(0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00)))
                    continue
                self.problem('the text has half a \\u pair on its own, and that is not a character.')
            if 0xDC00 <= code <= 0xDFFF:
                self.problem('the text has half a \\u pair on its own, and that is not a character.')
            out.append(chr(code))

    def hex4(self):
        if self.i + 4 > len(self.chars):
            self.problem('a \\u escape needs four hex digits.')
        digits = ''.join(self.chars[self.i:self.i + 4])
        for one in digits:
            if one not in '0123456789abcdefABCDEF':
                self.problem('a \\u escape needs four hex digits, and "' + digits + '" is not one.')
        self.i += 4
        return int(digits, 16)

    def number(self):
        start = self.i
        negative = False
        if self.chars[self.i] == '-':
            negative = True
            self.i += 1
        if self.i >= len(self.chars) or not ('0' <= self.chars[self.i] <= '9'):
            self.problem('at character ' + str(start + 1) + ' I expected a number, and found ' +
                         self.found() + '.')
        whole = ''
        if self.chars[self.i] == '0':
            whole = '0'
            self.i += 1
            if self.i < len(self.chars) and '0' <= self.chars[self.i] <= '9':
                self.problem('a JSON number can\'t start with 0, and the one at character ' +
                             str(start + 1) + ' does.')
        else:
            while self.i < len(self.chars) and '0' <= self.chars[self.i] <= '9':
                whole += self.chars[self.i]
                self.i += 1
        fraction = ''
        if self.i < len(self.chars) and self.chars[self.i] == '.':
            self.i += 1
            if self.i >= len(self.chars) or not ('0' <= self.chars[self.i] <= '9'):
                self.problem('after the dot in a number I need a digit, and found ' + self.found() + '.')
            while self.i < len(self.chars) and '0' <= self.chars[self.i] <= '9':
                fraction += self.chars[self.i]
                self.i += 1
        exponent = 0
        if self.i < len(self.chars) and (self.chars[self.i] == 'e' or self.chars[self.i] == 'E'):
            self.i += 1
            sign = 1
            if self.i < len(self.chars) and (self.chars[self.i] == '+' or self.chars[self.i] == '-'):
                if self.chars[self.i] == '-':
                    sign = -1
                self.i += 1
            if self.i >= len(self.chars) or not ('0' <= self.chars[self.i] <= '9'):
                self.problem('after "e" in a number I need a digit, and found ' + self.found() + '.')
            amount = 0
            while self.i < len(self.chars) and '0' <= self.chars[self.i] <= '9':
                amount = amount * 10 + (ord(self.chars[self.i]) - 48)
                if amount > JSON_MAX_DIGITS:
                    self.problem('that number is too big for Bowline to keep exactly.')
                self.i += 1
            exponent = sign * amount
        return json_number(whole, fraction, exponent, negative)


def json_number(whole, fraction, exponent, negative):
    digits = whole + fraction
    if len(digits) > JSON_MAX_DIGITS:
        raise JsonProblem('that number has more than ' + str(JSON_MAX_DIGITS) + ' digits, and Bowline '
                          'won\'t cut it short.')
    place = exponent - len(fraction)
    if abs(place) > JSON_MAX_DIGITS:
        raise JsonProblem('that number is too big for Bowline to keep exactly.')
    number = int(digits)
    if negative:
        number = -number
    if place >= 0:
        return number * pow10(place)
    return make_decimal(number, place)


# How a value looks inside an error message: text in quotes, cut short so a
# whole paragraph of text does not swallow the message.
def sample(value):
    if isinstance(value, str):
        cut = value[:24] + '...' if len(value) > 24 else value
        return '"' + cut + '"'
    if is_collection(value):
        text = json_text(value)
        return text[:24] + '...' if len(text) > 24 else text
    return show(value)


# How a type is named inside a sentence: "text" or "a number", "a list", "a map".
def type_words(declared):
    if declared == 'text':
        return 'text'
    if declared == 'truth':
        return 'true or false'
    return 'a ' + declared


def describe_wrong(value):
    # The end of a sentence that says what a value is instead of what it should be.
    if isinstance(value, Secret):
        return 'a secret, which only goes to a connector'
    if isinstance(value, Connector):
        return 'a connector, which is not text or a number'
    if is_condition(value):
        return 'true or false'
    if isinstance(value, str):
        return sample(value) + ', which is text'
    if isinstance(value, list):
        return sample(value) + ', which is a list'
    if isinstance(value, dict):
        return sample(value) + ', which is a map'
    return sample(value) + ', which is a number'


def what_it_is(value):
    # The same, for a sentence that reads "but 5 is a number."
    if isinstance(value, Secret):
        return 'a secret is not a value you can show or work with'
    if isinstance(value, Connector):
        return 'a connector is not a value you can show or work with'
    if is_condition(value):
        return 'true or false'
    if isinstance(value, str):
        return sample(value) + ' is text'
    if isinstance(value, list):
        return sample(value) + ' is a list'
    if isinstance(value, dict):
        return sample(value) + ' is a map'
    return sample(value) + ' is a number'


# A decimal as a plain float, only where a number is genuinely needed (@wait).
# Nothing in Bowline's arithmetic goes through this.
def to_number(value):
    if isinstance(value, int) and not isinstance(value, bool):
        return float(value)
    digits = digit_string(value.c)
    sign = -1.0 if value.c < 0 else 1.0
    if len(digits) + value.e > 320:
        return sign * math.inf
    return sign * float(digits) * math.pow(10, value.e)


def calculate(op, left, right, line):
    # Do one operation, or stop with a plain-words error.
    if isinstance(left, (Secret, Connector)) or isinstance(right, (Secret, Connector)):
        which = left if isinstance(left, (Secret, Connector)) else right
        raise BowlineError(line, show(which) + ' is not text or a number, so "' + op + '" can\'t use it. '
                        'A secret goes to telegram(...) or service(...), and a connector to @get, @post, '
                        '@listen or @answer.')
    if is_condition(left) or is_condition(right):
        raise BowlineError(line, 'I can\'t use "' + op + '" with true or false. True and false are '
                        'answers, not numbers.')

    if is_collection(left) or is_collection(right):
        which = left if is_collection(left) else right
        raise BowlineError(line, 'You can\'t use "' + op + '" with ' + type_words(value_type(which)) +
                        '. A list and a map are asked for things with at, add, put, drop, count and '
                        'has; they don\'t do arithmetic.')

    left_is_text = isinstance(left, str)
    right_is_text = isinstance(right, str)

    # --- text and numbers never mix
    if left_is_text or right_is_text:
        if op == '+' and left_is_text and right_is_text:
            return left + right  # joining two texts is allowed
        if op == '+':
            raise BowlineError(line, "You can't add text and a number. Text joins only with text, "
                            'and numbers add only to numbers.')
        raise BowlineError(line, 'You can\'t use "' + op + '" with text. Text can only be joined with "+".')

    # --- division, the dangerous one
    if op == '/':
        if is_zero(right):
            raise BowlineError(line, "You can't divide by zero.")
        return divide(left, right, line)

    # --- whole numbers stay exact and can be as big as memory allows
    if isinstance(left, int) and isinstance(right, int):
        if op == '+':
            return left + right
        if op == '-':
            return left - right
        return left * right

    # --- decimals: exact arithmetic, or a plain refusal instead of quiet rounding
    a = to_decimal(left)
    b = to_decimal(right)
    if op == '+':
        result = dec_add(a, b)
    elif op == '-':
        result = dec_sub(a, b)
    else:
        result = dec_mul(a, b)
    value, inexact = round_to_precision(result)
    if inexact:
        raise BowlineError(line, 'That answer has more than ' + str(PRECISION) + ' digits, and Bowline won\'t cut it short.')
    return value


def divide(left, right, line):
    # Exact division: either it comes out even, or Bowline says it can't.
    if isinstance(left, int) and isinstance(right, int) and left % right == 0:
        return left // right
    exact = exact_quotient(to_decimal(left), to_decimal(right))
    if exact is None:
        rounded = None
    else:
        rounded, inexact = round_to_precision(exact)
        if inexact:
            rounded = None
    if rounded is None:
        raise BowlineError(line, show(left) + ' / ' + show(right) + ' doesn\'t come out exactly; it goes on '
                        'forever. Bowline won\'t round it for you. Write the decimal you want, like 3.333.')
    return rounded


# Are two values the same? A number is the same as another number with the same
# value, text with the same letters, and a list or a map item by item.
def same_value(left, right):
    left_type = value_type(left)
    if left_type != value_type(right):
        return False
    if left_type == 'number':
        return compare_numbers(left, right) == 0
    if left_type == 'text':
        return left == right
    if left_type == 'list':
        if len(left) != len(right):
            return False
        for position in range(len(left)):
            if not same_value(left[position], right[position]):
                return False
        return True
    if left_type == 'map':
        if len(left) != len(right):
            return False
        for key in left:
            if key not in right or not same_value(left[key], right[key]):
                return False
        return True
    return left == right


def compare(op, left, right, line):
    # One comparison, or a plain-words refusal. Text is only compared for
    # being the same, because putting text in order means guessing about
    # capitals and accents.
    if isinstance(left, (Secret, Connector)) or isinstance(right, (Secret, Connector)):
        which = left if isinstance(left, (Secret, Connector)) else right
        raise BowlineError(line, show(which) + ' is not text or a number, so it can\'t be compared.')
    left_type = value_type(left)
    right_type = value_type(right)

    if left_type == 'truth' or right_type == 'truth':
        if left_type != right_type:
            other = right if left_type == 'truth' else left
            raise BowlineError(line, 'I can\'t compare true or false with ' + sample(other) +
                            '. Both sides have to be the same type.')
        if op == '==':
            return left == right
        if op == '!=':
            return left != right
        raise BowlineError(line, 'I can only compare true or false with == and !=.')

    if left_type != right_type:
        raise BowlineError(line, 'I can\'t compare ' + sample(left) + ' (' + left_type + ') with ' +
                        sample(right) + ' (' + type_words(right_type) + '). Both sides have to be the same type.')

    if left_type == 'text':
        if op == '==':
            return left == right
        if op == '!=':
            return left != right
        raise BowlineError(line, 'I can only compare text with == and !=. Putting text in order would '
                        'mean guessing about capitals and accents, so Bowline won\'t.')

    if left_type == 'list' or left_type == 'map':
        if op == '==':
            return same_value(left, right)
        if op == '!=':
            return not same_value(left, right)
        raise BowlineError(line, 'I can only compare ' + type_words(left_type) + ' with == and !=. '
                        'Putting ' + ('lists' if left_type == 'list' else 'maps') + ' in order would mean '
                        'guessing, so Bowline won\'t.')

    order = compare_numbers(left, right)
    if op == '==':
        return order == 0
    if op == '!=':
        return order != 0
    if op == '<':
        return order < 0
    if op == '>':
        return order > 0
    if op == '<=':
        return order <= 0
    return order >= 0


# ---------------------------------------------------------------------------
# 3b. NAMES AND SCOPES: a name is looked for from the inside out.
# ---------------------------------------------------------------------------

def find_scope(state, name):
    for scope in reversed(state['scopes']):
        if name in scope['vars']:
            return scope
    return None


def unknown_variable(state, name, line):
    if state['func_name']:
        return BowlineError(line, 'I don\'t know a variable called "' + name + '" inside "' +
                         state['func_name'] + '". A command only sees its own names, so pass it as a '
                         'parameter.')
    seen = state['seen'].get(name)
    if seen is not None and seen['in_block']:
        return BowlineError(line, 'I don\'t know a variable called "' + name + '" here. The one on line ' +
                         str(seen['line']) + ' lives only inside its block.')
    return BowlineError(line, 'I don\'t know a variable called "' + name + '". Declare it first, like: ~ ' +
                     name + ' : number = 0')


def not_a_condition(value, line):
    if is_condition(value):
        return None
    if isinstance(value, str):
        return BowlineError(line, 'A ? needs a comparison, like: ? age > 12 {. ' + sample(value) +
                         ' is text, and text is not true or false.')
    return BowlineError(line, 'A ? needs a comparison, like: ? age > 12 {. ' + show(value) +
                     ' is a number, and a number is not true or false.')


def check_type(name, declared, value, line):
    # A value may only go into a variable of its own type.
    actual = value_type(value)
    if actual == declared:
        return value
    if actual in ('secret', 'connector'):
        raise BowlineError(line, '"' + name + '" is a ' + declared + ' variable, and ' + what_it_is(value) +
                        '. Declare it ' + actual + ': ~ ' + name + ' : ' + actual + ' = ...')
    if actual == 'truth':
        raise BowlineError(line, '"' + name + '" is a ' + declared + ' variable, but true or false is not ' +
                        type_words(declared) + '. Change the type of "' + name + '" to truth, or give it ' +
                        type_words(declared) + '.')
    if declared == 'text' and actual == 'number':
        fix = 'Change the type to number, or write the text in quotes.'
    elif declared == 'number' and actual == 'text':
        fix = 'Change the type to text, or drop the quotes.'
    else:
        fix = ('Change the type of "' + name + '" to ' + actual + ', or give it ' +
               type_words(declared) + '.')
    raise BowlineError(line, '"' + name + '" is a ' + declared + ' variable, but ' + sample(value) + ' is ' +
                    type_words(actual) + '. ' + fix)


# ---------------------------------------------------------------------------
# 3c. THE VALUES: one node of the tree becomes one value.
# ---------------------------------------------------------------------------

def evaluate(node, state):
    kind = node[0]

    if kind == 'number' or kind == 'text' or kind == 'truth':
        return node[1]

    if kind == 'name':
        name = node[1]
        scope = find_scope(state, name)
        if scope is None:
            raise unknown_variable(state, name, node[2])
        return scope['vars'][name]

    if kind == 'neg':
        value = evaluate(node[1], state)
        if isinstance(value, str):
            raise BowlineError(node[2], "You can't put a minus in front of text.")
        if is_collection(value):
            raise BowlineError(node[2], "You can't put a minus in front of " +
                            type_words(value_type(value)) + '.')
        if is_condition(value):
            raise BowlineError(node[2], "You can't put a minus in front of true or false. A comparison "
                            'belongs in a ? line.')
        if is_decimal(value):
            return make_decimal(-value.c, value.e)
        return -value

    if kind == 'not':
        value = evaluate(node[1], state)
        if not is_condition(value):
            raise BowlineError(node[2], '"!" means not, so it needs a comparison after it, like: '
                            '!(age > 12). ' + what_it_is(value) + ', and that is not true or false.')
        return not value

    if kind == 'compare':
        left = evaluate(node[2], state)
        right = evaluate(node[3], state)
        return compare(node[1], left, right, node[4])

    if kind == 'bool':
        op = node[1]
        line = node[4]
        left = evaluate(node[2], state)
        if not is_condition(left):
            raise BowlineError(line, '"' + op + '" needs a comparison on each side, like: age > 12 && '
                            'age < 20. ' + what_it_is(left) + ', and that is not true or false.')
        if op == '&&' and left is False:
            return False
        if op == '||' and left is True:
            return True
        right = evaluate(node[3], state)
        if not is_condition(right):
            raise BowlineError(line, '"' + op + '" needs a comparison on each side, like: age > 12 && '
                            'age < 20. ' + what_it_is(right) + ', and that is not true or false.')
        return right

    if kind == 'read':
        target = evaluate(node[1], state)
        if not isinstance(target, str):
            raise BowlineError(node[2], '@read needs a file name in quotes, like: ~ note : text = '
                            '@read "note.txt"')
        return read_file(target, node[2], state)

    if kind == 'lines':
        target = evaluate(node[1], state)
        if not isinstance(target, str):
            raise BowlineError(node[2], '@lines needs a file name in quotes, like: ~ lines : list = '
                            '@lines "note.txt"')
        return read_lines(target, node[2], state)

    if kind == 'env':
        return read_env(evaluate(node[1], state), node[2], node[3], state)

    if kind == 'secret':
        where = evaluate(node[1], state)
        if not isinstance(where, str):
            raise BowlineError(node[2], '@secret needs the name of the file the token is in, in quotes')
        return read_secret(where, node[2], state)

    if kind == 'listen':
        connector = evaluate(node[1], state)
        if not isinstance(connector, Connector):
            raise BowlineError(node[2], '@listen needs a connector, like: ~ messages : list = @listen bot')
        return telegram_listen(connector, state, node[2])

    if kind == 'answer':
        connector = evaluate(node[1], state)
        if not isinstance(connector, Connector):
            raise BowlineError(node[4], '@answer needs a connector first, like: @answer bot message "hello"')
        message = evaluate(node[2], state)
        return telegram_answer(connector, message, evaluate(node[3], state), state, node[4])

    if kind == 'get':
        parts = node[1]
        line = node[2]
        first = evaluate(parts[0], state)
        if isinstance(first, Connector):
            path = evaluate(parts[1], state) if len(parts) > 1 else ''
            params = evaluate(parts[2], state) if len(parts) > 2 else None
            return connector_get(first, path, params, state, line)
        if len(parts) > 1:
            raise BowlineError(line, '@get takes one address, like: @get "https://example.com". To send a '
                            'token with it, make a connector first: ~ api : connector = '
                            'service("https://example.com", key), then @get api "/things"')
        if not isinstance(first, str):
            raise BowlineError(line, '@get needs a URL in quotes, like: ~ res : map = @get '
                            '"https://example.com"')
        return http_request('GET', first, None, None, line, state)

    if kind == 'post':
        parts = node[1]
        line = node[2]
        first = evaluate(parts[0], state)
        if isinstance(first, Connector):
            path = evaluate(parts[1], state)
            if len(parts) < 3:
                raise BowlineError(line, '@post needs the body too, a map: @post bot "sendMessage" '
                                'map("chat_id", 123, "text", "hello")')
            return connector_post(first, path, evaluate(parts[2], state), state, line)
        if len(parts) < 3:
            raise BowlineError(line, '@post needs the content type and the body, like: @post '
                            '"https://example.com" "application/json" tojson(person)')
        kind_text = evaluate(parts[1], state)
        body = evaluate(parts[2], state)
        if not isinstance(first, str):
            raise BowlineError(line, '@post needs a URL in quotes, like: ~ res : map = '
                            '@post "https://example.com" "application/json" tojson(person)')
        if not isinstance(kind_text, str):
            raise BowlineError(line, '@post needs the content type in quotes, like: "application/json", '
                            'and ' + what_it_is(kind_text) + '.')
        if not isinstance(body, str):
            raise BowlineError(line, '@post sends text, and ' + what_it_is(body) + '. For JSON, write '
                            'tojson(value).')
        return http_request('POST', first, kind_text, body, line, state)

    if kind == 'builtin':
        return call_builtin(node, state)

    if kind == 'call':
        return call_command(node, state)

    # kind == 'bin': an operation with a left and a right side
    op = node[1]
    line = node[4]
    left = evaluate(node[2], state)
    right = evaluate(node[3], state)
    return calculate(op, left, right, line)


# ---------------------------------------------------------------------------
# 3d. COMMANDS: ^ defines one, name(...) calls one.
#     A command sees its own parameters and nothing else, so nothing far away
#     can change what it works with.
# ---------------------------------------------------------------------------

def literal_text(node):
    # How a default reads in a signature: the value itself when it is written
    # as one, and a plain stand-in when it is anything else.
    if isinstance(node, list) and len(node) >= 2 and node[0] in ('text', 'number', 'truth'):
        return show(node[1])
    return '(a value)'


def signature(params):
    parts = []
    for one in params:
        shown = one[0] + ' : ' + one[1]
        if len(one) > 2 and one[2] is not None:
            shown += ' = ' + literal_text(one[2])
        parts.append(shown)
    return '(' + ', '.join(parts) + ')'


def call_command(node, state):
    name = node[1]
    arg_nodes = node[2]
    line = node[3]

    fn = state['funcs'].get(name)
    if fn is None:
        if find_scope(state, name) is not None:
            raise BowlineError(line, '"' + name + '" is a variable, not a command. Commands are made '
                            'with ^.')
        raise BowlineError(line, 'I don\'t know a command called "' + name + '". Define it first with ^, '
                        'like: ^ ' + name + '(n : number) : number {')

    defaults = fn.get('defaults') or {}
    required = 0
    for param in fn['params']:
        if param[0] not in defaults:
            required += 1

    if len(arg_nodes) > len(fn['params']) or len(arg_nodes) < required:
        if required == len(fn['params']):
            if len(fn['params']) == 0:
                wanted = 'no arguments'
            elif len(fn['params']) == 1:
                wanted = '1 argument ' + signature(fn['params'])
            else:
                wanted = str(len(fn['params'])) + ' arguments ' + signature(fn['params'])
        elif required == 0:
            wanted = ('no more than 1 argument ' if len(fn['params']) == 1
                      else 'no more than ' + str(len(fn['params'])) + ' arguments ') + signature(fn['params'])
        elif required == 1:
            wanted = 'at least 1 argument ' + signature(fn['params'])
        else:
            wanted = 'at least ' + str(required) + ' arguments ' + signature(fn['params'])
        gave = '1' if len(arg_nodes) == 1 else str(len(arg_nodes))
        raise BowlineError(line, '"' + name + '" needs ' + wanted + ', but I gave it ' + gave + '.')

    args = []
    for arg_node in arg_nodes:
        args.append(evaluate(arg_node, state))
    for param in fn['params'][len(args):]:
        args.append(defaults[param[0]])
    for i, arg in enumerate(args):
        param = fn['params'][i]
        if value_type(arg) != param[1]:
            if is_condition(arg):
                wrong = 'true or false is not ' + type_words(param[1])
            else:
                wrong = what_it_is(arg)
            raise BowlineError(line, '"' + name + '" needs ' + type_words(param[1]) + ' for "' + param[0] +
                            '", but ' + wrong + '.')

    depth = state.get('trace')
    if depth is not None:
        state['io'].write('  ' * depth + '-> ' + name + '(' + ', '.join(show(one) for one in args) + ')\n')
        state['trace'] = depth + 1
    try:
        value = run_command_body(fn, args, line, state)
    except BowlineError:
        if depth is not None:
            state['trace'] = depth
            state['io'].write('  ' * depth + '<- stopped with a mistake\n')
        raise
    if depth is not None:
        state['trace'] = depth
        state['io'].write('  ' * depth + '<- ' + show(value) + '\n')
    return value


def run_command_body(fn, args, line, state):
    saved_scopes = state['scopes']
    saved_func = state['func_name']
    state['depth'] += 1
    returned = False
    result = None
    try:
        if state['depth'] > MAX_DEPTH:
            raise BowlineError(line, '"' + fn['name'] + '" called itself more than ' + str(MAX_DEPTH) +
                            ' times deep, so Bowline stopped it. A command that calls itself needs a ? '
                            'that ends it.')
        scope = {'vars': {}, 'lines': {}}
        for i, param in enumerate(fn['params']):
            scope['vars'][param[0]] = args[i]
            scope['lines'][param[0]] = fn['line']
        state['scopes'] = [scope]
        state['func_name'] = fn['name']
        try:
            exec_statements(fn['body'], state)
        except BowlineReturn as signal:
            if value_type(signal.value) != fn['ret_type']:
                raise BowlineError(signal.line, '"' + fn['name'] + '" gives back ' + type_words(fn['ret_type']) +
                                ', but < gave ' + describe_wrong(signal.value) + '.')
            result = signal.value
            returned = True
    finally:
        state['scopes'] = saved_scopes
        state['func_name'] = saved_func
        state['depth'] -= 1

    if not returned:
        raise BowlineError(fn['close_line'], '"' + fn['name'] + '" gives back ' + type_words(fn['ret_type']) +
                        ', but it reached its end without a < line.')
    return result


# ---------------------------------------------------------------------------
# 3e. THE BUILT-IN COMMANDS: the handful of things every program needs, and
#     that a program can't build for itself.
#
#     list(...)            a list of the values, in order
#     map(k, v, ...)       a map, from text keys to values
#     at(c, k)             one thing out of a list (by number) or a map (by key)
#     put(c, k, v)         a new collection with that position or key set
#     add(xs, v)           a new list with one more thing at the end
#     drop(c, k)           a new collection without that position or key
#     count(c)             how many things are in a list, a map or text
#     has(c, k)            whether it holds that thing (a condition, for a ? line)
#     tojson(v)            the value as JSON text
#     fromjson(t)          JSON text as a value
#     response(s, t, b)    a response map for a & route
#
# They give a value back, so they are called like a command you wrote yourself:
# at(notes, 0). Their names are taken: "at" can't also be a variable or a
# command of your own, because one name has to mean one thing.
# ---------------------------------------------------------------------------

def call_builtin(node, state):
    name = node[1]
    args = []
    for one in node[2]:
        args.append(evaluate(one, state))
    return run_builtin(name, args, node[3])


def want_arguments(name, args, wanted, line):
    if len(args) == wanted:
        return
    raise BowlineError(line, '"' + name + '" needs ' + str(wanted) + ' arguments, but I gave it ' +
                    str(len(args)) + '.')


def list_position(items, key, line, allow_end):
    if is_condition(key):
        raise BowlineError(line, 'A list position is a number, and true or false is not one.')
    if isinstance(key, str):
        raise BowlineError(line, 'A list position is a number, and ' + sample(key) + ' is text.')
    if is_decimal(key):
        raise BowlineError(line, show(key) + ' is not a whole number, and a list position has to be one.')
    if key < 0:
        raise BowlineError(line, 'A list position starts at 0, so ' + show(key) + ' is not one.')
    if len(items) == 0:
        raise BowlineError(line, 'That list is empty, so there is no position ' + show(key) + '.')
    highest = len(items) if allow_end else len(items) - 1
    if key > highest:
        raise BowlineError(line, 'That list has ' + str(len(items)) + (' item' if len(items) == 1 else ' items') +
                        ', so the positions are 0 to ' + str(len(items) - 1) + '. ' + show(key) +
                        ' is not one of them.')
    return key


def map_value(container, key, line):
    if not isinstance(key, str):
        raise BowlineError(line, 'A map\'s key is text, and ' + what_it_is(key) + '.')
    if key not in container:
        raise BowlineError(line, 'There is no key "' + key + '" in that map. ' + keys_sentence(container))
    return container[key]


def keys_sentence(container):
    if not container:
        return 'That map has no keys yet.'
    return 'It has: ' + ', '.join('"' + one + '"' for one in container) + '.'


def run_builtin(name, args, line):
    if name in ('telegram', 'discord', 'service'):
        return make_connector(name, args, line)

    if name == 'list':
        for one in args:
            if isinstance(one, (Secret, Connector)):
                raise BowlineError(line, show(one) + ' can\'t go into a list. Give it straight to the '
                                'command that uses it.')
        return list(args)

    if name == 'map':
        if len(args) % 2 != 0:
            raise BowlineError(line, '"map" needs a key and a value for each thing, so the count has to be '
                            'even. I gave it ' + str(len(args)) + '.')
        for one in args:
            if isinstance(one, (Secret, Connector)):
                raise BowlineError(line, show(one) + ' can\'t go into a map. Give it straight to the '
                                'command that uses it.')
        result = {}
        for position in range(0, len(args), 2):
            key = args[position]
            if not isinstance(key, str):
                raise BowlineError(line, 'A map\'s key is text, and ' + what_it_is(key) + '.')
            if key in result:
                raise BowlineError(line, 'The map has the key "' + key + '" twice.')
            result[key] = args[position + 1]
        return result

    if name == 'at':
        want_arguments(name, args, 2, line)
        container = args[0]
        key = args[1]
        if isinstance(container, list):
            return container[list_position(container, key, line, False)]
        if isinstance(container, dict):
            return map_value(container, key, line)
        raise BowlineError(line, '"at" looks in a list or a map, and ' + what_it_is(container) + '.')

    if name == 'put':
        want_arguments(name, args, 3, line)
        container = args[0]
        key = args[1]
        value = args[2]
        if isinstance(container, list):
            position = list_position(container, key, line, True)
            copy = list(container)
            if position == len(copy):
                copy.append(value)
            else:
                copy[position] = value
            return copy
        if isinstance(container, dict):
            if not isinstance(key, str):
                raise BowlineError(line, 'A map\'s key is text, and ' + what_it_is(key) + '.')
            copy = dict(container)
            copy[key] = value
            return copy
        raise BowlineError(line, '"put" sets something in a list or a map, and ' + what_it_is(container) + '.')

    if name == 'add':
        want_arguments(name, args, 2, line)
        if not isinstance(args[0], list):
            raise BowlineError(line, '"add" puts one more thing at the end of a list, and ' +
                            what_it_is(args[0]) + '.')
        copy = list(args[0])
        copy.append(args[1])
        return copy

    if name == 'drop':
        want_arguments(name, args, 2, line)
        container = args[0]
        key = args[1]
        if isinstance(container, list):
            position = list_position(container, key, line, False)
            copy = list(container)
            del copy[position]
            return copy
        if isinstance(container, dict):
            map_value(container, key, line)
            copy = dict(container)
            del copy[key]
            return copy
        raise BowlineError(line, '"drop" takes something out of a list or a map, and ' +
                        what_it_is(container) + '.')

    if name == 'count':
        want_arguments(name, args, 1, line)
        one = args[0]
        if isinstance(one, (list, dict, str)):
            return len(one)
        raise BowlineError(line, '"count" counts a list, a map or text, and ' + what_it_is(one) + '.')

    if name == 'random':
        want_arguments(name, args, 1, line)
        how_many = args[0]
        if is_condition(how_many) or isinstance(how_many, (str, list, dict)):
            raise BowlineError(line, '"random" needs how many numbers to choose from, like: random(6), and ' +
                            what_it_is(how_many) + '.')
        if is_decimal(how_many):
            raise BowlineError(line, '"random" needs a whole number, and ' + show(how_many) + ' is not one.')
        if how_many < 1:
            raise BowlineError(line, '"random" needs 1 or more to choose from, and ' + show(how_many) +
                            ' is not one.')
        if how_many > 1000000:
            raise BowlineError(line, '"random" can choose from up to a million numbers, and ' +
                            show(how_many) + ' is more than that.')
        return random.randrange(how_many)

    if name == 'now':
        if args:
            raise BowlineError(line, '"now" takes nothing between its brackets, like: now()')
        moment = time.localtime()
        return {
            'text': time.strftime('%Y-%m-%d %H:%M:%S', moment),
            'date': time.strftime('%Y-%m-%d', moment),
            'time': time.strftime('%H:%M:%S', moment),
            'weekday': time.strftime('%A', moment),
            'stamp': int(time.time() * 1000),
        }

    if name == 'split':
        want_arguments(name, args, 2, line)
        whole = args[0]
        cut = args[1]
        if not isinstance(whole, str):
            raise BowlineError(line, '"split" cuts text, and ' + what_it_is(whole) + '.')
        if not isinstance(cut, str):
            raise BowlineError(line, '"split" cuts at a piece of text, and ' + what_it_is(cut) + '.')
        if cut == '':
            raise BowlineError(line, '"split" needs something to cut at, and "" is nothing. Try " " or ",".')
        return whole.split(cut)

    if name == 'join':
        want_arguments(name, args, 2, line)
        items = args[0]
        between = args[1]
        if not isinstance(items, list):
            raise BowlineError(line, '"join" puts a list of text together, and ' + what_it_is(items) + '.')
        if not isinstance(between, str):
            raise BowlineError(line, '"join" puts text between the things in the list, and ' +
                            what_it_is(between) + '.')
        for position in range(len(items)):
            if not isinstance(items[position], str):
                raise BowlineError(line, 'Everything in that list has to be text to join it, and ' +
                                what_it_is(items[position]) + ' at position ' + str(position) + '.')
        return between.join(items)

    if name == 'trim':
        want_arguments(name, args, 1, line)
        whole = args[0]
        if not isinstance(whole, str):
            raise BowlineError(line, '"trim" takes text, and ' + what_it_is(whole) + '.')
        return whole.strip()

    if name == 'has':
        want_arguments(name, args, 2, line)
        container = args[0]
        key = args[1]
        if isinstance(container, list):
            for one in container:
                if same_value(one, key):
                    return True
            return False
        if isinstance(container, dict):
            if not isinstance(key, str):
                raise BowlineError(line, 'A map\'s key is text, and ' + what_it_is(key) + '.')
            return key in container
        if isinstance(container, str):
            if not isinstance(key, str):
                raise BowlineError(line, 'Text holds text, so "has" looks for text, and ' +
                                what_it_is(key) + '.')
            return key in container
        raise BowlineError(line, '"has" looks in a list, a map or text, and ' + what_it_is(container) + '.')

    if name == 'tojson':
        want_arguments(name, args, 1, line)
        try:
            return json_text(args[0])
        except JsonProblem as problem:
            raise BowlineError(line, 'I can\'t write that as JSON: ' + problem.message + '.')

    if name == 'fromjson':
        want_arguments(name, args, 1, line)
        if not isinstance(args[0], str):
            raise BowlineError(line, '"fromjson" reads JSON text, and ' + what_it_is(args[0]) + '.')
        try:
            return read_json(args[0])
        except JsonProblem as problem:
            raise BowlineError(line, 'I can\'t read that as JSON: ' + problem.message)

    if name == 'response':
        want_arguments(name, args, 3, line)
        check_response_parts(args[0], args[1], args[2], line)
        return {'status': args[0], 'type': args[1], 'body': args[2]}

    raise BowlineError(line, 'I don\'t know a command called "' + name + '".')


def check_response_parts(status, kind, body, line):
    if (isinstance(status, str) or is_condition(status) or is_collection(status) or is_decimal(status)
            or status < 100 or status > 599):
        raise BowlineError(line, 'A response status is a whole number from 100 to 599, and ' +
                        describe_wrong(status) + '.')
    if not isinstance(kind, str):
        raise BowlineError(line, 'A response type is text, like "text/html; charset=utf-8", and ' +
                        what_it_is(kind) + '.')
    if not isinstance(body, str):
        raise BowlineError(line, 'A response body is text, and ' + what_it_is(body) + '. For JSON, '
                        'write tojson(value).')


def each_items(collection, line):
    # A list walks position by position, a map key by key, and text character
    # by character. Every one of them is (where it is, what is there).
    if isinstance(collection, list):
        return list(enumerate(collection))
    if isinstance(collection, dict):
        return list(collection.items())
    if isinstance(collection, str):
        return list(enumerate(collection))
    raise BowlineError(line, '"%" walks through a list, a map or text, and ' + what_it_is(collection) + '.')


def run_route(route, request, line, state):
    # A & route is a block that gives a response back with <, so it runs with
    # one scope of its own, exactly like a command body.
    saved_scopes = state['scopes']
    saved_func = state['func_name']
    saved_return = state['return_ok']
    state['scopes'] = [{'vars': {}, 'lines': {}}]
    state['func_name'] = None
    state['return_ok'] = True
    response = None
    returned = False
    where = line
    try:
        if route['param'] is not None:
            scope = state['scopes'][-1]
            scope['vars'][route['param']] = request
            scope['lines'][route['param']] = route['line']
        try:
            exec_statements(route['children'], state)
        except BowlineReturn as signal:
            response = signal.value
            returned = True
            where = signal.line
    finally:
        state['scopes'] = saved_scopes
        state['func_name'] = saved_func
        state['return_ok'] = saved_return

    if not returned:
        raise BowlineError(route['close_line'], 'The route "' + route['method'] + ' ' + route['path'] +
                        '" gives back a response, but it reached its end without a < line.')
    if not isinstance(response, dict):
        raise BowlineError(where, 'A & route gives back a response map, and < gave ' +
                        describe_wrong(response) + '.')
    for key in response:
        if key not in ('status', 'type', 'body'):
            raise BowlineError(where, 'A response has status, type and body, and "' + key +
                            '" is not one of them.')
    status = response.get('status', 200)
    kind = response.get('type', 'text/html; charset=utf-8')
    body = response.get('body', '')
    check_response_parts(status, kind, body, where)
    return (status, kind, body)


# ---------------------------------------------------------------------------
# 4. THE RUNNER: one line at a time, stop at the first mistake.
# ---------------------------------------------------------------------------

def parse_line(text, line):
    parser = Parser(lex(text, line), line)
    statement = parser.parse_statement()
    if statement is None:
        return None
    parser.expect_end()
    return statement


def exec_statements(nodes, state):
    for node in nodes:
        if node['kind'] == 'line':
            state['current_line'] = node['line']
            statement = parse_line(node['text'], node['line'])
            if statement is not None:
                run_statement(statement, state, node['line'])
        else:
            run_block(node, state)


def exec_block(nodes, state):
    state['scopes'].append({'vars': {}, 'lines': {}})
    try:
        exec_statements(nodes, state)
    finally:
        state['scopes'].pop()


def repeat_count(value, line):
    # A truth is not a count: it is the condition of a loop, and run_block has
    # already taken it. What is left here has to be a whole number of times.
    if isinstance(value, str):
        raise BowlineError(line, '* needs a whole number of times or a condition, like: * 3 { or: ' +
                        '* x < 10 {, not ' + sample(value) + '.')
    if is_collection(value):
        raise BowlineError(line, '* needs a whole number of times or a condition, like: * 3 { or: ' +
                        '* x < 10 {, not ' + sample(value) + '.')
    if is_decimal(value):
        raise BowlineError(line, show(value) + ' is not a whole number. * needs a whole number of '
                        'times, like: * 3 {')
    if value < 0:
        raise BowlineError(line, '* can\'t repeat ' + show(value) + ' times. Use zero or more.')
    return value


def place(state, line, file_label):
    # "line 5" inside this file, "line 5 of lib.bow" when it is another one, so
    # a message about two files can never be read as two lines of one file.
    here = CURRENT_FILE[0] or state['main_name']
    there = file_label or state['main_name']
    if there == here:
        return str(line)
    return str(line) + ' of ' + there


def run_block(node, state):
    state['current_line'] = node['header_line']
    if node.get('raw'):
        run_laptop_block(node, state)
        return
    header = parse_line(node['header'], node['header_line'])
    if header is None:
        return
    kind = header[0]

    if kind == 'if':
        condition = evaluate(header[1], state)
        problem = not_a_condition(condition, node['header_line'])
        if problem is not None:
            raise problem
        if condition:
            exec_block(node['children'], state)
        elif node['else_block'] is not None:
            exec_block(node['else_block']['children'], state)
        return

    if kind == 'retry':
        run_retry(header, node, state)
        return

    if kind == 'every':
        run_every(header, node, state)
        return

    if kind == 'cron':
        run_cron(header, node, state)
        return

    if kind == 'trace':
        run_trace(node, state)
        return

    if kind == 'queue' and header[2] == 'as':
        run_queue(header, node, state)
        return

    if kind == 'try':
        run_try(node, state)
        return

    if kind == 'watch':
        watch_block(header, node, state)
        return

    if kind == 'repeat':
        value = evaluate(header[1], state)
        if is_condition(value):
            # A truth repeats while it stays true, and it is asked again before
            # every pass, so something inside the block has to change it. The
            # cap is there for the loop that would otherwise never end: it stops
            # the program with a sentence instead of letting it sit there.
            passes = 0
            while value:
                if passes >= MAX_PASSES:
                    raise BowlineError(node['header_line'], '* repeated ' + str(MAX_PASSES) +
                                    ' times and the condition was still true, so Bowline stopped it. '
                                    'A * that repeats while something is true needs something '
                                    'inside the block to make it false.')
                exec_block(node['children'], state)
                passes += 1
                value = evaluate(header[1], state)
            return
        times = repeat_count(value, node['header_line'])
        for _ in range(times):
            exec_block(node['children'], state)
        return

    if kind == 'func':
        if node['depth'] > 0:
            raise BowlineError(node['header_line'], 'A ^ command has to be written at the top of the file, '
                            'not inside a block.')
        name = header[1]
        if name in state['funcs']:
            other = state['funcs'][name]
            raise BowlineError(node['header_line'], '"' + name + '" is already a command (' +
                            place(state, other['line'], other.get('file')) + '). Pick a different name.')
        existing = find_scope(state, name)
        if existing is not None:
            raise BowlineError(node['header_line'], '"' + name + '" is already a variable (line ' +
                            str(existing['lines'][name]) + '), so it can\'t also be a command.')
        defaults = {}
        for param in header[2]:
            if len(param) > 2 and param[2] is not None:
                value = check_type(param[0], param[1], evaluate(param[2], state), node['header_line'])
                defaults[param[0]] = value
        state['funcs'][name] = {
            'name': name,
            'params': header[2],
            'defaults': defaults,
            'ret_type': header[3],
            'body': node['children'],
            'line': node['header_line'],
            'close_line': node['close_line'],
            'file': CURRENT_FILE[0]
        }
        return

    if kind == 'each':
        collection = evaluate(header[3], state)
        items = each_items(collection, node['header_line'])
        for where, value in items:
            state['scopes'].append({'vars': {}, 'lines': {}})
            try:
                scope = state['scopes'][-1]
                if header[1] is not None:
                    scope['vars'][header[1]] = where
                    scope['lines'][header[1]] = header[4]
                scope['vars'][header[2]] = value
                scope['lines'][header[2]] = header[4]
                exec_statements(node['children'], state)
            finally:
                state['scopes'].pop()
        return

    if kind == 'route':
        if node['depth'] > 0:
            raise BowlineError(node['header_line'], 'A & route has to be written at the top of the file, '
                            'not inside a block.')
        key = header[1] + ' ' + header[2]
        if key in state['routes']:
            other = state['routes'][key]
            raise BowlineError(node['header_line'], '"' + key + '" is already a route (' +
                            place(state, other['line'], other.get('file')) +
                            '). One address is answered once.')
        state['routes'][key] = {
            'method': header[1],
            'path': header[2],
            'param': header[3],
            'children': node['children'],
            'line': node['header_line'],
            'close_line': node['close_line'],
            'file': CURRENT_FILE[0]
        }
        return

    raise BowlineError(node['header_line'], 'I don\'t know how to start a block with that. A block '
                    'starts with ? condition {, ! {, * times {, ^ name(...) : type { or '
                    '& "GET" "/path" (request : map) {')


def run_statement(statement, state, line):
    kind = statement[0]

    if kind == 'decl':
        name = statement[1]
        type_name = statement[2]
        existing = find_scope(state, name)
        if existing is not None:
            raise BowlineError(line, '"' + name + '" already exists (line ' + str(existing['lines'][name]) +
                            '). Use ' + name + ' = ... to change it, or pick a different name.')
        if name in state['funcs']:
            raise BowlineError(line, '"' + name + '" is already a command (line ' +
                            str(state['funcs'][name]['line']) + '), so it can\'t also be a variable.')
        value = check_type(name, type_name, evaluate(statement[3], state), line)
        scope = state['scopes'][-1]
        scope['vars'][name] = value
        scope['lines'][name] = line
        state['seen'][name] = {'line': line,
                               'in_block': len(state['scopes']) > 1 or bool(state['func_name'])}
        return

    if kind == 'set':
        name = statement[1]
        scope = find_scope(state, name)
        if scope is None:
            seen = state['seen'].get(name)
            if seen is not None and seen['in_block']:
                raise BowlineError(line, 'I can\'t change "' + name + '" here. It was declared on line ' +
                                str(seen['line']) + ' inside a block, so it only lives in that block.')
            raise BowlineError(line, '"' + name + '" was never declared with ~, so I can\'t change it. '
                            'Declare it first, like: ~ ' + name + ' : number = 0')
        value = check_type(name, value_type(scope['vars'][name]), evaluate(statement[2], state), line)
        scope['vars'][name] = value
        return

    if kind == 'out':
        value = evaluate(statement[1], state)
        state['io'].write(show(value) + '\n')
        return

    if kind == 'drop':
        evaluate(statement[1], state)
        return

    if kind == 'return':
        if not state['func_name'] and not state['return_ok']:
            raise BowlineError(line, '"<" gives a value back from inside a ^ command or a & route, and this '
                            'line is not inside one.')
        raise BowlineReturn(evaluate(statement[1], state), line)

    if kind == 'wait':
        seconds = evaluate(statement[1], state)
        if isinstance(seconds, str):
            raise BowlineError(line, '@wait needs a number of seconds, like: @wait 2')
        if is_condition(seconds):
            raise BowlineError(line, '@wait needs a number of seconds, like: @wait 2, not true or false.')
        if is_collection(seconds):
            raise BowlineError(line, '@wait needs a number of seconds, like: @wait 2, not ' +
                            sample(seconds) + '.')
        if is_negative(seconds):
            raise BowlineError(line, '@wait can\'t wait for less than zero seconds.')
        pause(seconds, line)
        return

    if kind == 'run':
        command = evaluate(statement[1], state)
        if not isinstance(command, str):
            raise BowlineError(line, '@run needs a command in quotes, like: @run "echo hi"')
        if ask('run this command', [command], state, line):
            run_command(command, line, state)
        return

    if kind == 'send':
        message = evaluate(statement[1], state)
        if not isinstance(message, str):
            raise BowlineError(line, '?send needs the message in quotes, like: ?send "meet me at seven", '
                            'and ' + describe_wrong(message) + '.')
        password = None
        if len(statement) > 2:
            password = evaluate(statement[2], state)
            if not isinstance(password, str):
                raise BowlineError(line, '?send needs the password in quotes too, like: ?send "meet me at '
                                'seven" "open sesame", and ' + describe_wrong(password) + '.')
        state['io'].write(hidden_code(message, password, line) + '\n')
        return

    if kind == 'receive':
        code = evaluate(statement[1], state)
        if not isinstance(code, str):
            raise BowlineError(line, '?receive needs the code in quotes, like the one ?send prints, and ' +
                            describe_wrong(code) + '.')
        password = None
        if len(statement) > 2:
            password = evaluate(statement[2], state)
            if not isinstance(password, str):
                raise BowlineError(line, '?receive needs the password in quotes too, like: ?receive "the '
                                'code" "open sesame", and ' + describe_wrong(password) + '.')
        flags, body = read_code(code, line)
        if flags == 1 and password is None:
            # The code has a password and the line did not give one, so ask for
            # it here instead of turning the person away.
            password = ask_password(state, line)
        state['io'].write(hidden_message(flags, body, password, line) + '\n')
        return

    if kind == 'write':
        target = evaluate(statement[1], state)
        if not isinstance(target, str):
            raise BowlineError(line, '@write needs a file name in quotes, like: @write "note.txt" "hello"')
        value = evaluate(statement[2], state)
        if is_condition(value):
            raise BowlineError(line, 'A comparison gives true or false, and @write needs text or a number. '
                            'Use the comparison in a ? line.')
        text = show(value)
        lines = [target, 'and put this text in it:'] + text.split('\n')
        if ask('write this file', lines, state, line):
            write_file(target, text, line, state)
        return

    if kind == 'canvas':
        target = evaluate(statement[1], state)
        if not isinstance(target, str):
            raise BowlineError(line, '@canvas needs a file name in quotes, like: @canvas "art.html" '
                            'list(map("kind", "circle", "x", 500, "y", 500, "size", 300, "color", "red"))')
        shapes = canvas_shapes(evaluate(statement[2], state), line)
        how_many = str(len(shapes)) + (' shape' if len(shapes) == 1 else ' shapes')
        if ask('draw this page', [target, 'with ' + how_many + ' in it, and then open it.'], state, line):
            write_file(target, canvas_page(shapes), line, state)
            state['io'].open_target(target, line, state)
        return

    if kind == 'open':
        target = evaluate(statement[1], state)
        if not isinstance(target, str):
            raise BowlineError(line, '@open needs a name in quotes, like: @open "note.txt"')
        if ask('open this', [target], state, line):
            state['io'].open_target(target, line, state)
        return

    if kind == 'use':
        target = evaluate(statement[1], state)
        if not isinstance(target, str):
            raise BowlineError(line, '@use needs a file name in quotes, like: @use "lib.bow"')
        if ask('read and run this file', [target], state, line):
            use_file(target, line, state)
        return

    if kind == 'test':
        run_tests(state, line)
        return

    if kind == 'log':
        write_log(evaluate(statement[1], state), evaluate(statement[2], state), statement[3], state)
        return

    if kind == 'doc':
        show_docs(statement[1], statement[2], state, statement[3])
        return

    if kind == 'queue' and statement[2] == 'add':
        queue_add(statement, state)
        return

    if kind == 'answer':
        connector = evaluate(statement[1], state)
        if not isinstance(connector, Connector):
            raise BowlineError(line, '@answer needs a connector first, like: @answer bot message "hello"')
        message = evaluate(statement[2], state)
        telegram_answer(connector, message, evaluate(statement[3], state), state, line)
        return

    if kind == 'serve':
        port = evaluate(statement[1], state)
        folder = evaluate(statement[2], state)
        if not isinstance(folder, str):
            raise BowlineError(line, '@serve needs a folder name in quotes, like: @serve 8080 "site"')
        number = serve_port(port, line)
        serve_folder(number, folder, line, state)


def serve_port(value, line):
    if isinstance(value, str) or is_condition(value) or is_collection(value):
        raise BowlineError(line, '@serve needs a port number first, like: @serve 8080 "site"')
    if is_decimal(value):
        raise BowlineError(line, show(value) + ' is not a whole port number. @serve 8080 "site" is how '
                        'it looks.')
    if value < 1 or value > 65535:
        raise BowlineError(line, '@serve needs a port from 1 to 65535. ' + show(value) + ' is not one.')
    return value


def write_log(target, text, line, state):
    # A line in a file with the time in front of it, so a program that runs with
    # no window still leaves a trail somebody can read afterwards.
    if not isinstance(target, str):
        raise BowlineError(line, '@log needs a file name in quotes, like: @log "bot.log" "started"')
    if not isinstance(text, str):
        raise BowlineError(line, '@log writes text, and ' + what_it_is(text) + '.')
    path = resolve_path(state, target)
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        raise BowlineError(line, 'I can\'t write that log: there is no folder called "' + folder + '".')
    if not ask('add a line to this log', [target, 'with the time in front of it, saying:', text],
               state, line):
        return
    stamp = time.strftime('%Y-%m-%d %H:%M:%S')
    try:
        with open(path, 'a', encoding='utf-8') as handle:
            handle.write(stamp + ' ' + text + '\n')
    except OSError as error:
        raise BowlineError(line, 'I can\'t write to "' + target + '": ' + str(error))


def read_env(name, fallback_node, line, state):
    if not isinstance(name, str) or not name.strip():
        raise BowlineError(line, '@env needs the name of an environment variable in quotes, like: '
                        '@env "HOME"')
    value = os.environ.get(name)
    if value is not None:
        return value
    if fallback_node is not None:
        fallback = evaluate(fallback_node, state)
        if not isinstance(fallback, str):
            raise BowlineError(line, 'The fallback for @env is text, and ' + what_it_is(fallback) + '.')
        return fallback
    raise BowlineError(line, 'There is no environment variable called "' + name + '". Set it, or give a '
                    'fallback: @env "' + name + '" "the default"')


def show_docs(name, text_node, state, line):
    if name is None:
        if not state['funcs']:
            state['io'].write('(there are no commands yet: a command is made with ^)\n')
            return
        for command in sorted(state['funcs']):
            told = state['docs'].get(command)
            state['io'].write('  ' + command + signature(state['funcs'][command]['params']) + '  ' +
                              (told if told else '(no doc yet)') + '\n')
        return
    if name not in state['funcs']:
        raise BowlineError(line, 'There is no command called "' + name + '", so there is nothing to '
                        'say about it.')
    if text_node is None:
        told = state['docs'].get(name)
        if told is None:
            state['io'].write('(no doc yet for ' + name + ')\n')
        else:
            state['io'].write(told + '\n')
        return
    text = evaluate(text_node, state)
    if not isinstance(text, str):
        raise BowlineError(line, '@doc needs the words in quotes, and ' + what_it_is(text) + '.')
    state['docs'][name] = text


def run_trace(node, state):
    # A readable trace of the commands the lines under it call: one line going
    # in with the values, one coming out with the answer, indented by depth.
    saved = state['trace']
    state['trace'] = 0
    try:
        exec_block(node['children'], state)
    finally:
        state['trace'] = saved


# ---------------------------------------------------------------------------
# 4x. FIVE THINGS A PROGRAM DOES OVER AND OVER: its own tests, a retry, a
#     clock, a calendar and a queue.
#
#     @test                                    run the commands named test...
#     @retry 3 times waiting 2 { ... }         try again when the network fails
#     @every 30 seconds { ... }                run the block again and again
#     @cron "*/5 * * * *" { ... }              run it when the clock matches
#     @queue "jobs" add "text"                 put something in a queue
#     @queue "jobs" as job { ... }             take things out, one at a time
# ---------------------------------------------------------------------------

TEST_PREFIX = 'test'
RETRY_MOST = 100
RETRY_LONGEST = 3600


def run_tests(state, line):
    # A test is a command whose name starts with "test", that takes nothing and
    # gives back true or false. One line per test, and a failing test stops the
    # program at the end with a sentence, so the shell sees a non-zero exit.
    found = []
    for name in sorted(state['funcs']):
        if not name.startswith(TEST_PREFIX):
            continue
        fn = state['funcs'][name]
        if fn['params']:
            raise BowlineError(fn['line'], 'The test "' + name + '" takes parameters, so I can\'t run it '
                            'on its own. A test takes nothing and gives back true or false, like: '
                            '^ test_double() : truth { < double(2) == 4 }')
        found.append(name)
    if not found:
        raise BowlineError(line, 'I found no tests. A test is a command whose name starts with "test", '
                        'takes nothing, and gives back true or false, like: ^ test_double() : truth { '
                        '< double(2) == 4 }')
    failed = []
    for name in found:
        try:
            answer = call_command(['call', name, [], line], state)
        except BowlineError as problem:
            failed.append(name)
            state['io'].write('FAIL  ' + name + '  ' + problem.detail + '\n')
            continue
        if answer is True:
            state['io'].write('ok    ' + name + '\n')
        elif answer is False:
            failed.append(name)
            state['io'].write('FAIL  ' + name + '  it gave back false\n')
        else:
            failed.append(name)
            state['io'].write('FAIL  ' + name + '  a test gives back true or false, and it gave back ' +
                              what_it_is(answer) + '\n')
    total = len(found)
    state['io'].write(show(total) + (' test, ' if total == 1 else ' tests, ') + show(len(failed)) +
                      ' failed.\n')
    if failed:
        raise BowlineError(line, show(len(failed)) + ' of ' + show(total) + ' tests failed: ' +
                        ', '.join(failed))


def retry_times(value, line):
    if isinstance(value, str) or is_condition(value) or is_collection(value) or is_decimal(value):
        raise BowlineError(line, '@retry needs a whole number of tries, like: @retry 3 times waiting 2 {')
    if value < 1:
        raise BowlineError(line, '@retry needs at least one try, like: @retry 3 times waiting 2 {')
    if value > RETRY_MOST:
        raise BowlineError(line, '@retry won\'t try more than ' + str(RETRY_MOST) + ' times.')
    return value


def retry_wait(value, line):
    if isinstance(value, str) or is_condition(value) or is_collection(value):
        raise BowlineError(line, '@retry needs a number of seconds to wait, like: @retry 3 times waiting 2 {')
    amount = to_number(value)
    if amount < 0 or math.isnan(amount) or math.isinf(amount):
        raise BowlineError(line, '@retry needs a number of seconds to wait, and 0 or more is a number.')
    if amount > RETRY_LONGEST:
        raise BowlineError(line, '@retry won\'t wait more than ' + str(RETRY_LONGEST) + ' seconds.')
    return value


def run_retry(header, node, state):
    # Only a failure to reach something is worth trying again: a mistake in the
    # program is not, and saying so is better than retrying it three times.
    line = header[3]
    times = retry_times(evaluate(header[1], state), line)
    wait = retry_wait(evaluate(header[2], state), line)
    attempt = 1
    while True:
        try:
            exec_block(node['children'], state)
        except BowlineError as problem:
            if getattr(problem, 'kind', None) != 'reach':
                state['io'].write_err('Bowline: that is not something trying again would fix (' +
                                      problem.detail + '), so I did not retry it.\n')
                raise
            if attempt >= times:
                state['io'].write_err('Bowline: I tried ' + show(attempt) + ' times and it still did not '
                                      'work: ' + problem.detail + '\n')
                raise
            state['io'].write_err('Bowline: try ' + show(attempt) + ' of ' + show(times) + ' did not work (' +
                                  problem.detail + '). Waiting ' + show(wait) +
                                  (' second' if to_number(wait) == 1 else ' seconds') + ' and trying again.\n')
            watch_sleep(wait, state)
            if state['stop_requested']:
                raise
            attempt += 1
            continue
        if attempt > 1:
            state['io'].write_err('Bowline: it worked on try ' + show(attempt) + ' of ' + show(times) + '.\n')
        return


def run_every(header, node, state):
    line = header[2]
    seconds = watch_seconds(evaluate(header[1], state), line)
    lines = str(len(node['children'])) + (' line' if len(node['children']) == 1 else ' lines')
    state['io'].write_err('Bowline: running the ' + lines + ' under it every ' + show(seconds) +
                          (' second' if seconds == 1 else ' seconds') + ', starting now. Ctrl+C stops it.\n')
    try:
        while not state['stop_requested']:
            exec_block(node['children'], state)
            if state['stop_requested']:
                break
            watch_sleep(seconds, state)
    except KeyboardInterrupt:
        state['io'].write_err('Bowline: stopped.\n')


CRON_FIELDS = [
    ('minute', 0, 59),
    ('hour', 0, 23),
    ('day of the month', 1, 31),
    ('month', 1, 12),
    ('day of the week', 0, 6),
]


def cron_number(text, low, high, name, line):
    if not text.isdigit():
        raise BowlineError(line, 'In the ' + name + ' of that schedule I can read numbers, * , - and /, '
                        'and "' + text + '" is none of them.')
    value = int(text)
    if value < low or value > high:
        raise BowlineError(line, 'The ' + name + ' of a schedule goes from ' + str(low) + ' to ' +
                        str(high) + ', and ' + str(value) + ' is outside that.')
    return value


def cron_field(text, name, low, high, line):
    # One field: *, 5, 1-4, */5, 1-10/2, and any of those joined with commas.
    allowed = set()
    for part in text.split(','):
        if part == '':
            raise BowlineError(line, 'In the ' + name + ' of that schedule there is an empty piece, '
                            'between two commas.')
        step = 1
        base = part
        if '/' in part:
            base, _, step_text = part.partition('/')
            if not step_text.isdigit() or int(step_text) < 1:
                raise BowlineError(line, 'In the ' + name + ' of that schedule, "/' + step_text + '" is '
                                'not a step. A step looks like */5.')
            step = int(step_text)
        if base == '*':
            start, end = low, high
        elif '-' in base:
            first, _, second = base.partition('-')
            start = cron_number(first, low, high, name, line)
            end = cron_number(second, low, high, name, line)
            if start > end:
                raise BowlineError(line, 'In the ' + name + ' of that schedule, "' + base + '" goes '
                                'backwards.')
        else:
            start = end = cron_number(base, low, high, name, line)
        for value in range(start, end + 1, step):
            allowed.add(value)
    return allowed


def cron_schedule(text, line):
    fields = text.split()
    if len(fields) != 5:
        raise BowlineError(line, '@cron needs five fields, like "*/5 * * * *": minute, hour, day of the '
                        'month, month, day of the week. That one has ' + str(len(fields)) + '.')
    parsed = []
    for position, (name, low, high) in enumerate(CRON_FIELDS):
        parsed.append(cron_field(fields[position], name, low, high, line))
    return parsed


def cron_matches(parsed, when):
    minute, hour, day, month, weekday = parsed
    # A day has to match both the day of the month and the day of the week when
    # both are given, so nothing happens on a day the schedule did not name.
    return (when.tm_min in minute and when.tm_hour in hour and when.tm_mday in day
            and when.tm_mon in month and (when.tm_wday + 1) % 7 in weekday)


def run_cron(header, node, state):
    line = header[2]
    text = evaluate(header[1], state)
    if not isinstance(text, str):
        raise BowlineError(line, '@cron needs the schedule in quotes, like: @cron "*/5 * * * *" {')
    parsed = cron_schedule(text, line)
    state['io'].write_err('Bowline: watching the clock for "' + text + '". It looks once a minute and '
                          'never in between. Ctrl+C stops it.\n')
    last = None
    try:
        while not state['stop_requested']:
            now = time.localtime()
            stamp = time.strftime('%Y-%m-%d %H:%M', now)
            if stamp != last and cron_matches(parsed, now):
                last = stamp
                exec_block(node['children'], state)
                now = time.localtime()
            watch_sleep(max(1, 60 - now.tm_sec), state)
    except KeyboardInterrupt:
        state['io'].write_err('Bowline: stopped.\n')


QUEUE_DONE = 'done'
QUEUE_FAILED = 'failed'


def queue_folder(state, name, line):
    if not isinstance(name, str) or not name.strip():
        raise BowlineError(line, '@queue needs the name of a folder in quotes, like: @queue "jobs" as job {')
    path = resolve_path(state, name)
    if os.path.exists(path) and not os.path.isdir(path):
        raise BowlineError(line, '"' + name + '" is a file, so it can\'t be the queue folder.')
    try:
        os.makedirs(path, exist_ok=True)
        os.makedirs(os.path.join(path, QUEUE_DONE), exist_ok=True)
        os.makedirs(os.path.join(path, QUEUE_FAILED), exist_ok=True)
    except OSError as error:
        raise BowlineError(line, 'I can\'t make the queue folder "' + name + '": ' + str(error))
    return path


def queue_add(header, state):
    # A thing put in the queue is a file, written under a temporary name and
    # then renamed, so a half-written one is never picked up.
    line = header[4]
    folder = queue_folder(state, evaluate(header[1], state), line)
    text = evaluate(header[3], state)
    if not isinstance(text, str):
        raise BowlineError(line, '@queue add puts text in the queue, and ' + what_it_is(text) + '. For a '
                        'map, write tojson(value).')
    stamp = time.strftime('%Y%m%d-%H%M%S')
    count = 0
    while True:
        name = stamp + '-' + str(os.getpid()) + '-' + str(count) + '.txt'
        target = os.path.join(folder, name)
        if not os.path.exists(target):
            break
        count += 1
    spare = target + '.tmp'
    try:
        with open(spare, 'w', encoding='utf-8', newline='') as handle:
            handle.write(text)
        os.replace(spare, target)
    except OSError as error:
        raise BowlineError(line, 'I can\'t put that in the queue: ' + str(error))


def queue_waiting(folder):
    found = []
    try:
        entries = os.listdir(folder)
    except OSError:
        return found
    for entry in entries:
        if not entry.endswith('.txt'):
            continue
        path = os.path.join(folder, entry)
        if os.path.isfile(path):
            found.append(entry)
    found.sort()
    return found


def run_queue(header, node, state):
    # One at a time, oldest first, and an item only leaves the queue when the
    # block under it has finished. If the program dies while an item is being
    # worked on, the item is still there, so it runs again next time.
    line = header[4]
    folder = queue_folder(state, evaluate(header[1], state), line)
    name = header[3]
    state['io'].write_err('Bowline: taking things from "' + os.path.basename(folder) + '" one at a time. '
                          'Ctrl+C stops it.\n')
    try:
        while not state['stop_requested']:
            waiting = queue_waiting(folder)
            if not waiting:
                watch_sleep(1, state)
                continue
            entry = waiting[0]
            path = os.path.join(folder, entry)
            try:
                with open(path, 'r', encoding='utf-8', errors='replace') as handle:
                    text = handle.read()
            except OSError as error:
                raise BowlineError(line, 'I can\'t read "' + entry + '" from the queue: ' + str(error))
            item = {'name': entry, 'text': text, 'path': path}
            try:
                state['scopes'].append({'vars': {name: item}, 'lines': {name: node['header_line']}})
                try:
                    exec_statements(node['children'], state)
                finally:
                    state['scopes'].pop()
            except BowlineError as problem:
                gone = os.path.join(folder, QUEUE_FAILED, entry)
                try:
                    shutil.move(path, gone)
                    with open(gone + '.error.txt', 'w', encoding='utf-8') as handle:
                        handle.write(problem.message + '\n')
                except OSError as error:
                    raise BowlineError(line, 'I can\'t move "' + entry + '" out of the queue: ' + str(error))
                state['io'].write_err('Bowline: "' + entry + '" went wrong (' + problem.detail +
                                      '), so it is in ' + QUEUE_FAILED + '/ and the queue carries on.\n')
                continue
            try:
                shutil.move(path, os.path.join(folder, QUEUE_DONE, entry))
            except OSError as error:
                raise BowlineError(line, 'I can\'t move "' + entry + '" to ' + QUEUE_DONE + '/: ' + str(error))
    except KeyboardInterrupt:
        state['io'].write_err('Bowline: stopped taking things from the queue.\n')


# ---------------------------------------------------------------------------
# 4x. THE LAPTOP: @laptop ... @laptopstop.
#
#     @laptop
#     mkdir today
#     echo hello > today/note.txt
#     @laptopstop
#
#     Everything between the two lines is a command for the laptop, written the
#     way it would be typed there, and the run carries it over word for word: no
#     Bowline parsing, no rewriting, no quoting on the way. @laptopstop gives the
#     run back to Bowline, so the lines under it are Bowline again.
#
#     Three rules keep this from becoming a hole in the language:
#       - the Bowline app is the only thing that runs a line on the laptop.
#         Bowline the interpreter never runs one itself, not even on the machine
#         it is running on: it hands the line to the app's inbox, the app runs
#         it, and the answer comes back the same way. A closed app is opened; no
#         app at all stops the run with a sentence that says how to get one.
#       - it only happens inside a block. Nothing outside @laptop ... @laptopstop
#         ever reaches the laptop, and the pair cannot be left open: a missing
#         @laptopstop is a mistake that names the line of the @laptop.
#       - the person still decides. With --ask on, the block shows every line it
#         is about to run and waits for one y, the same way @run does. A .bow
#         file cannot turn that off, and cannot turn it on.
#
#     A line that fails stops the run there, on its own line number, instead of
#     letting the rest of the block run on top of a half-finished job.
# ---------------------------------------------------------------------------

def laptop_lines(node):
    # The commands in a block, in order, each with the line it was written on.
    # A blank line or a comment is skipped: it says nothing to the laptop.
    commands = []
    for child in node['children']:
        if child['kind'] != 'line':
            continue
        text = child['text'].strip()
        if text == '' or text.startswith('#'):
            continue
        commands.append((child['line'], text))
    return commands


def run_laptop_block(node, state):
    commands = laptop_lines(node)
    if not commands:
        raise BowlineError(node['header_line'], '@laptop has nothing under it. Write the commands on the '
                        'lines under it, and @laptopstop after them.')
    if not ask('run these commands on the laptop', [text for _, text in commands], state,
               node['header_line']):
        return
    for number, text in commands:
        state['current_line'] = number
        state['io'].write('laptop> ' + text + '\n')
        try:
            code = laptop.run(text, state, number, number)
        except laptop.LaptopProblem as problem:
            # A problem with the app is a problem with the block, so the
            # sentence points at the @laptop line, not at the command under it.
            raise BowlineError(node['header_line'], str(problem))
        if code != 0:
            raise BowlineError(number, 'the laptop command failed (exit code ' + str(code) + '): ' + text)


# ---------------------------------------------------------------------------
# 4y. WATCHING: when this happens, do that.
#
#     @watch telegram bot as message { ... }
#     @watch file "notes.txt" as change { ... }
#     @watch web "https://example.com/status" as answer every 30 { ... }
#
#     The header says exactly what is watched and what the thing that arrives
#     is called, and the block under it runs once each time it arrives, with
#     that name holding one map. Nothing is guessed: no block runs before the
#     thing it watches has happened, and what arrives is always the same shape.
# ---------------------------------------------------------------------------

WATCH_WORDS = ['telegram', 'file', 'web']


def run_try(node, state):
    # @try runs its lines, and if one of them stops with a mistake the block
    # under "if it fails as problem" runs instead, with the mistake in hand. The
    # mistake is never swallowed: the branch is not optional, and what it says
    # is there to read or to print. Ctrl+C and a stop are not mistakes, so they
    # go straight through.
    failure = node.get('else_block')
    if failure is None:
        raise BowlineError(node['header_line'], 'This "@try" has no "if it fails" block, so a mistake in '
                        'it would stop the program. Say what happens, on the line after its closing }: '
                        'if it fails as problem { ... }')
    name = failure.get('fail_name')
    try:
        exec_block(node['children'], state)
    except BowlineError as problem:
        told = {
            'message': problem.detail,
            'line': problem.line if isinstance(problem.line, int) and not isinstance(problem.line, bool) else 0,
            'text': problem.message
        }
        state['scopes'].append({'vars': {name: told}, 'lines': {name: failure['header_line']}})
        try:
            exec_statements(failure['children'], state)
        finally:
            state['scopes'].pop()


def watch_seconds(value, line):
    if isinstance(value, str) or is_condition(value) or is_collection(value):
        raise BowlineError(line, '@watch needs a number of seconds after "every", like: every 30')
    if is_decimal(value):
        raise BowlineError(line, show(value) + ' is not a whole number of seconds.')
    if value < 1:
        raise BowlineError(line, '@watch can\'t check more than once a second. Write every 1 or more.')
    return value


def file_stamp(path, line):
    # What "the file changed" means: a different size, or a different moment of
    # writing. The text itself is not read here, so a big file costs nothing.
    try:
        info = os.stat(path)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise BowlineError(line, 'I can\'t look at "' + path + '" (' + str(error) + ').')
    return (info.st_size, getattr(info, 'st_mtime_ns', int(info.st_mtime * 1000000000)))


def watch_sleep(seconds, state):
    # Sleep in small steps, so Ctrl+C and a stop from the shell are felt at
    # once instead of after the whole wait.
    left = to_number(seconds)
    while left > 0 and not state['stop_requested']:
        step = 0.2 if left > 0.2 else left
        time.sleep(step)
        left -= step


def run_watch_body(node, name, event, state):
    # The block runs with the name the header gave it, holding one map. Its
    # other names are the program's, looked up from the outside in, exactly as
    # in every other block.
    state['scopes'].append({'vars': {name: event}, 'lines': {name: node['header_line']}})
    try:
        exec_statements(node['children'], state)
    finally:
        state['scopes'].pop()


def watch_block(header, node, state):
    what = header[1]
    line = header[5]
    name = header[3]
    subject = evaluate(header[2], state)
    seconds = 30 if what == 'web' else 1
    if header[4] is not None:
        seconds = watch_seconds(evaluate(header[4], state), line)
    lines = str(len(node['children'])) + (' line' if len(node['children']) == 1 else ' lines')

    if what == 'telegram':
        if not isinstance(subject, Connector):
            raise BowlineError(line, '@watch telegram needs a connector, like: @watch telegram bot as '
                            'message { ... }')
        if subject.kind != 'telegram':
            raise BowlineError(line, '@watch telegram needs the telegram connector, and this is ' +
                            subject.stand_in() + '.')
        action = 'watch ' + subject.host + ' for messages'
        question = ['and run the ' + lines + ' under it each time one arrives.',
                    'Ctrl+C stops it.']
    elif what == 'file':
        if not isinstance(subject, str):
            raise BowlineError(line, '@watch file needs the name of the file in quotes, like: @watch file '
                            '"notes.txt" as change { ... }')
        if not os.path.exists(resolve_path(state, subject)):
            raise BowlineError(line, 'I can\'t watch "' + subject + '": there is no file with that name '
                            'here. Make it first, so Bowline knows what to compare against.')
        action = 'watch the file "' + subject + '"'
        question = ['and run the ' + lines + ' under it each time it changes.',
                    'It looks at the size and the moment it was written, every ' +
                    show(seconds) + (' second' if seconds == 1 else ' seconds') + '.',
                    'Ctrl+C stops it.']
    else:
        if not isinstance(subject, str):
            raise BowlineError(line, '@watch web needs an address in quotes, like: @watch web '
                            '"https://example.com/status" as answer every 30 { ... }')
        if not (subject.startswith('http://') or subject.startswith('https://')):
            raise BowlineError(line, 'I can\'t watch "' + subject + '": an address starts with http:// or '
                            'https://.')
        action = 'ask ' + subject + ' every ' + show(seconds) + (' second' if seconds == 1 else ' seconds')
        question = ['and run the ' + lines + ' under it when it first answers and each time the answer '
                    'changes.', 'Ctrl+C stops it.']

    if not ask(action, question, state, line):
        return

    if what == 'file':
        path = resolve_path(state, subject)
        stamp = file_stamp(path, line)
        state['io'].write_err('Bowline: watching "' + subject + '". Ctrl+C stops it.\n')
        try:
            while not state['stop_requested']:
                watch_sleep(seconds, state)
                if state['stop_requested']:
                    break
                now = file_stamp(path, line)
                if now != stamp:
                    stamp = now
                    run_watch_body(node, name, {
                        'path': subject,
                        'size': now[0] if now is not None else 0,
                        'time': now[1] if now is not None else 0,
                        'gone': now is None
                    }, state)
        except KeyboardInterrupt:
            state['io'].write_err('Bowline: stopped watching "' + subject + '".\n')
        return

    if what == 'web':
        state['io'].write_err('Bowline: watching "' + subject + '" every ' + show(seconds) +
                              (' second' if seconds == 1 else ' seconds') + '. Ctrl+C stops it.\n')
        previous = None
        first = True
        try:
            while not state['stop_requested']:
                answer = http_request('GET', subject, None, None, line, state, quiet=True)
                body = answer['body']
                if first or body != previous:
                    run_watch_body(node, name, {
                        'status': answer['status'],
                        'body': body,
                        'changed': not first,
                        'before': previous if previous is not None else ''
                    }, state)
                    first = False
                previous = body
                if state['stop_requested']:
                    break
                watch_sleep(seconds, state)
        except KeyboardInterrupt:
            state['io'].write_err('Bowline: stopped watching "' + subject + '".\n')
        return

    state['io'].write_err('Bowline: watching ' + subject.host + ' for messages. Ctrl+C stops it.\n')
    try:
        while not state['stop_requested']:
            messages = telegram_listen(subject, state, line, quiet=True)
            for message in messages:
                run_watch_body(node, name, message, state)
                if state['stop_requested']:
                    break
    except KeyboardInterrupt:
        state['io'].write_err('Bowline: stopped watching ' + subject.host + '.\n')


# ---------------------------------------------------------------------------
# 4z. SECRETS AND CONNECTORS.
#
#     A token lives in a file next to the program and is read with @secret. A
#     secret has no way to be shown: everything that prints, joins, writes or
#     turns a value into JSON turns a secret into a stand-in first, so a token
#     cannot reach the screen, the output or a file by accident. The one thing
#     a secret can be given to is a connector.
#
#     A connector is where a service is, and which token it takes. @get, @post,
#     @listen and @answer are what talk through one, and they ask first only
#     when the person turned asking on, like everything else in the language.
# ---------------------------------------------------------------------------

# Where Telegram is. The address can be pointed at a stand-in server with
# BOWLINE_TELEGRAM_ADDRESS, which is how a bot is tried without a real token.
TELEGRAM_ADDRESS = os.environ.get('BOWLINE_TELEGRAM_ADDRESS', 'https://api.telegram.org')
# The same hook for Discord, so a bot can be tried against a stand-in server.
DISCORD_ADDRESS = os.environ.get('BOWLINE_DISCORD_ADDRESS', 'https://discord.com/api/v10')
TELEGRAM_WAIT = 25
CONNECTOR_MAX_BODY = 10 * 1024 * 1024


class Secret(object):
    # The token itself, and the file it came from. Nothing in Bowline prints a
    # Secret: show gives the stand-in, tojson refuses, and joining it onto text
    # is a mistake. So the only way out of the program is a request that was
    # asked about first.
    def __init__(self, text, where):
        self.text = text
        self.where = where

    def stand_in(self):
        return '<the secret from ' + self.where + '>'


class Connector(object):
    # Where a service is, and the token it takes. The token stays in here: an
    # address that carries it (Telegram puts it in the path) is built at the
    # moment of the call and never printed.
    def __init__(self, kind, base, secret=None, header=None, prefix=''):
        self.kind = kind
        self.base = base.rstrip('/')
        self.secret = secret
        self.header = header
        self.prefix = prefix
        self.offset = 0
        parts = urllib.parse.urlsplit(self.base)
        self.host = parts.hostname or self.base

    def stand_in(self):
        if self.kind == 'service':
            return '<a connector to ' + self.host + '>'
        return '<the ' + self.kind + ' connector to ' + self.host + '>'

    def address(self, path):
        path = (path or '').lstrip('/')
        if self.kind == 'telegram':
            token = self.secret.text if self.secret is not None else ''
            return self.base + '/bot' + token + '/' + path
        if not path:
            return self.base
        return self.base + '/' + path

    def shown_address(self, path):
        address = self.address(path)
        if self.secret is not None and self.secret.text:
            address = address.replace(self.secret.text, '<token>')
        return address


def need_secret(value, who, line):
    # A token is never typed straight into the program, because a program's
    # text can be printed. It comes from a file, as a secret.
    if isinstance(value, Secret):
        return value
    if isinstance(value, str):
        raise BowlineError(line, who + ' takes its token as a secret, so the token can\'t be printed by '
                        'accident. Read it from a file first: ~ key : secret = @secret "tg.key", then '
                        'write ' + who + '(key).')
    raise BowlineError(line, who + ' takes a secret, and ' + what_it_is(value) + '.')


def read_secret(target, line, state):
    # A token file sits next to the program, so that is looked in first: the
    # program's own folder, then the folder Bowline runs in.
    path = resolve_path(state, target)
    beside = os.path.join(state['file_dir'] or state['base_dir'], target)
    if not os.path.isabs(target) and os.path.exists(beside):
        path = beside
    try:
        with open(path, 'r', encoding='utf-8', newline='') as handle:
            text = handle.read()
    except FileNotFoundError:
        raise BowlineError(line, 'I can\'t find the token file "' + target + '". Put it next to the '
                        'program, with just the token on the first line.')
    except OSError as error:
        raise BowlineError(line, 'I can\'t read the token file "' + target + '" (' + str(error) + ').')
    text = text.strip()
    if not text:
        raise BowlineError(line, 'The token file "' + target + '" is empty.')
    if len(text) > 4096 or '\n' in text:
        raise BowlineError(line, 'The file "' + target + '" does not look like one token: it has more '
                        'than one line, or it is very long.')
    return Secret(text, os.path.basename(target))


def connector_headers(connector):
    headers = {}
    if connector.header and connector.secret is not None:
        headers[connector.header] = connector.prefix + connector.secret.text
    return headers


def query_string(params, line):
    pairs = []
    for key in params:
        if not isinstance(key, str):
            raise BowlineError(line, 'The names in that map are text, and ' + what_it_is(key) + '.')
        value = params[key]
        if is_collection(value):
            raise BowlineError(line, 'The value for "' + key + '" in that map is ' + what_it_is(value) +
                            '. A query value is text or a number.')
        if is_condition(value):
            text = 'true' if value else 'false'
        else:
            text = show(value)
        pairs.append(urllib.parse.quote(key, safe='') + '=' + urllib.parse.quote(text, safe=''))
    return '&'.join(pairs)


def connector_request(connector, method, path, params, body_text, state, line, action, question,
                      quiet=False):
    # One call through a connector: the address, the token in its header, and
    # the question first. Nothing here ever puts the token on the screen.
    url = connector.address(path)
    if params:
        text = query_string(params, line)
        if text:
            url += '?' + text
    kind = None
    if body_text is not None:
        kind = 'application/json; charset=utf-8'
    try:
        answer = http_request(method, url, kind, body_text, line, state,
                              headers=connector_headers(connector), action=action, question=question,
                              quiet=quiet)
    except BowlineError as problem:
        # A failed connection says which address it could not reach, and the
        # address of a Telegram call carries the token. Take it out first.
        if connector.secret is not None and connector.secret.text:
            said = str(problem.args[0]).replace(connector.secret.text, '<token>')
            problem.args = (said,)
            problem.message = said
            if getattr(problem, 'detail', None) is not None:
                problem.detail = str(problem.detail).replace(connector.secret.text, '<token>')
        raise
    try:
        answer['json'] = read_json(answer['body'])
    except JsonProblem:
        pass
    return answer


def connector_get(connector, path, params, state, line):
    if not isinstance(path, str):
        raise BowlineError(line, '@get needs the path in quotes after the connector, like: ~ res : map = '
                        '@get bot "getMe"')
    if params is not None and not isinstance(params, dict):
        raise BowlineError(line, 'After the path, @get takes a map of values to put in the address, and ' +
                        what_it_is(params) + '.')
    question = ['GET ' + connector.shown_address(path)]
    if params:
        question.append('with these values: ' + query_string(params, line))
    return connector_request(connector, 'GET', path, params, None, state, line,
                             'talk to ' + connector.host, question)


def connector_post(connector, path, body, state, line):
    if not isinstance(path, str):
        raise BowlineError(line, '@post needs the path in quotes after the connector, like: ~ res : map = '
                        '@post bot "sendMessage" map("chat_id", 123, "text", "hello")')
    if not isinstance(body, dict):
        raise BowlineError(line, '@post sends a map, and that becomes the JSON body, and ' +
                        what_it_is(body) + '.')
    text = json_text(body)
    question = ['POST ' + connector.shown_address(path), 'with this body:', text]
    return connector_request(connector, 'POST', path, None, text, state, line,
                             'send this to ' + connector.host, question)


def connector_json(answer, line):
    # The answer's body as a map or a list, or None when it is not JSON.
    if 'json' in answer:
        return answer['json']
    return None


def telegram_said_no(connector, answer, line):
    # Telegram answers 200 with ok:false for most of its own refusals, and the
    # description is the useful part. The token is never in it.
    said = connector_json(answer, line)
    code = None
    why = None
    if isinstance(said, dict):
        code = said.get('error_code')
        why = said.get('description')
    where = connector.secret.where if connector.secret is not None else 'the token file'
    head = 'Telegram said no'
    if code is not None:
        head += ' (' + show(code) + ')'
    if not isinstance(why, str) or not why:
        why = 'and gave no reason'
    raise BowlineError(line, head + ': ' + why + '. The token in "' + where + '" is the first thing to '
                    'check, then that the bot has been started in a chat.')


def telegram_ok(connector, answer, line):
    said = connector_json(answer, line)
    if not isinstance(said, dict) or said.get('ok') is not True:
        telegram_said_no(connector, answer, line)
    return said


def telegram_listen(connector, state, line, quiet=False):
    if connector.kind != 'telegram':
        raise BowlineError(line, '@listen waits for messages on a Telegram bot, and this is ' +
                        connector.stand_in() + '. Discord and other services have no way to wait for a '
                        'message: a program asks them again in a * loop instead.')
    params = {'timeout': TELEGRAM_WAIT, 'allowed_updates': ['message']}
    if connector.offset:
        params['offset'] = connector.offset
    question = ['POST ' + connector.shown_address('getUpdates'),
                'and wait up to ' + str(TELEGRAM_WAIT) + ' seconds for anything new.']
    answer = connector_request(connector, 'POST', 'getUpdates', None, json_text(params), state, line,
                               'talk to ' + connector.host + ' and wait for messages', question,
                               quiet=quiet)
    said = telegram_ok(connector, answer, line)
    updates = said.get('result')
    if not isinstance(updates, list):
        raise BowlineError(line, 'Telegram answered without a list of messages, so I can\'t read it.')
    messages = []
    for update in updates:
        if not isinstance(update, dict):
            continue
        number = update.get('update_id')
        if isinstance(number, int) and not isinstance(number, bool):
            if number + 1 > connector.offset:
                connector.offset = number + 1
        note = update.get('message')
        if not isinstance(note, dict):
            continue
        chat = note.get('chat')
        sender = note.get('from')
        chat_id = chat.get('id') if isinstance(chat, dict) else None
        who = ''
        if isinstance(sender, dict):
            who = sender.get('username') or sender.get('first_name') or ''
        text = note.get('text')
        messages.append({
            'update': number if isinstance(number, int) else 0,
            'message': note.get('message_id') if isinstance(note.get('message_id'), int) else 0,
            'chat': chat_id if isinstance(chat_id, int) else 0,
            'from': who if isinstance(who, str) else '',
            'text': text if isinstance(text, str) else ''
        })
    return messages


def telegram_answer(connector, message, text, state, line):
    if connector.kind != 'telegram':
        raise BowlineError(line, '@answer replies on a Telegram bot, and this is ' + connector.stand_in() + '.')
    if not isinstance(message, dict):
        raise BowlineError(line, '@answer takes one of the messages @listen gave you, and ' +
                        what_it_is(message) + '.')
    chat = message.get('chat')
    if not isinstance(chat, int) or isinstance(chat, bool) or chat == 0:
        raise BowlineError(line, 'That map has no "chat" in it, so I don\'t know who to answer. Use one of '
                        'the messages @listen gave you.')
    if not isinstance(text, str):
        raise BowlineError(line, '@answer needs the words in quotes, and ' + what_it_is(text) + '.')
    params = {'chat_id': chat, 'text': text}
    body = json_text(params)
    question = ['POST ' + connector.shown_address('sendMessage'),
                'to chat ' + show(chat) + ', with this text:', text]
    answer = connector_request(connector, 'POST', 'sendMessage', None, body, state, line,
                               'send a message to chat ' + show(chat) + ' on ' + connector.host, question)
    said = telegram_ok(connector, answer, line)
    result = said.get('result')
    if not isinstance(result, dict):
        result = {}
    return {
        'ok': True,
        'message': result.get('message_id') if isinstance(result.get('message_id'), int) else 0,
        'chat': chat,
        'text': text
    }


def make_connector(kind, args, line):
    # telegram(key), discord(key), service(address), service(address, key) and
    # service(address, key, "X-Api-Key").
    if kind == 'telegram':
        want_arguments('telegram', args, 1, line)
        return Connector('telegram', TELEGRAM_ADDRESS, need_secret(args[0], 'telegram', line))
    if kind == 'discord':
        want_arguments('discord', args, 1, line)
        return Connector('discord', DISCORD_ADDRESS, need_secret(args[0], 'discord', line),
                         'Authorization', 'Bot ')
    if len(args) < 1 or len(args) > 3:
        raise BowlineError(line, 'service takes an address, then the token if it needs one, then the name '
                        'of the header the token goes in: service("https://api.example.com", key)')
    address = args[0]
    if not isinstance(address, str):
        raise BowlineError(line, 'service needs the address in quotes, like: service("https://api.example.com")')
    if not (address.startswith('http://') or address.startswith('https://')):
        raise BowlineError(line, 'I can\'t use "' + address + '": an address starts with http:// or https://.')
    secret = None
    header = None
    prefix = ''
    if len(args) >= 2:
        secret = need_secret(args[1], 'service', line)
        header = 'Authorization'
        prefix = 'Bearer '
    if len(args) == 3:
        name = args[2]
        if not isinstance(name, str) or not name.strip():
            raise BowlineError(line, 'The third thing service takes is the name of the header, in quotes, '
                            'like: "X-Api-Key"')
        header = name.strip()
        prefix = 'Bearer ' if header.lower() == 'authorization' else ''
    return Connector('service', address, secret, header, prefix)


# ---------------------------------------------------------------------------
# 4a. THE BUILT-INS: the few places where Bowline reaches outside the program.
#     @run, @write and @open change the computer, so they ask first.
#     Everything here goes through state['io'], so the same interpreter runs in
#     a plain terminal and inside anything that embeds it.
# ---------------------------------------------------------------------------

def resolve_path(state, target):
    if os.path.isabs(target):
        return target
    return os.path.normpath(os.path.join(state['base_dir'], target))


def error_reason(error):
    code = getattr(error, 'errno', None)
    if code == errno.EACCES or code == errno.EPERM:
        return 'permission denied'
    if code == errno.EISDIR:
        return 'it is a folder, not a file'
    if code == errno.ENOSPC:
        return 'there is no room left on the disk'
    return str(error)


def read_file(target, line, state):
    # Read a whole file as text. The last newline is dropped.
    try:
        with open(resolve_path(state, target), 'r', encoding='utf-8', newline='') as handle:
            text = handle.read()
    except FileNotFoundError:
        raise BowlineError(line, 'I can\'t read "' + target + '": there is no such file here.')
    except IsADirectoryError:
        raise BowlineError(line, 'I can\'t read "' + target + '": it is a folder, not a file')
    except UnicodeDecodeError:
        raise BowlineError(line, 'I can\'t read "' + target + '": it is not text I can read.')
    except OSError as error:
        raise BowlineError(line, 'I can\'t read "' + target + '": ' + error_reason(error))
    if text.endswith('\r\n'):
        return text[:-2]
    if text.endswith('\n'):
        return text[:-1]
    return text


def write_file(target, text, line, state):
    # Write text to a file, with one newline at the end.
    try:
        with open(resolve_path(state, target), 'w', encoding='utf-8', newline='') as handle:
            handle.write(text + '\n')
    except FileNotFoundError:
        raise BowlineError(line, 'I can\'t write "' + target + '": the folder in front of it doesn\'t exist.')
    except IsADirectoryError:
        raise BowlineError(line, 'I can\'t write "' + target + '": it is a folder, not a file')
    except OSError as error:
        raise BowlineError(line, 'I can\'t write "' + target + '": ' + error_reason(error))


def read_lines(target, line, state):
    # The same text @read gives, cut into lines the same way a .bow file is cut,
    # so a file of one line is a list of one item and an empty file is an empty
    # list.
    return split_lines(read_file(target, line, state))


# ---------------------------------------------------------------------------
# @canvas: a drawing, as a page, opened.
#
#     @canvas "art.html" list(map("kind", "circle", "x", 500, "y", 500,
#                                "size", 300, "color", "#f7a072", "spin", 30))
#
# Every shape is a map with kind, x, y, size and color, and maybe spin, pulse
# and label. What comes out is one page on its own: one SVG, CSS animations, no
# JavaScript and nothing fetched from anywhere, so it moves on a computer with
# no internet. Both interpreters write the same bytes, so the page is built from
# fixed lines and every number in it is written by show_number.
# ---------------------------------------------------------------------------

CANVAS_KINDS = ['circle', 'square', 'triangle', 'ring', 'text']
CANVAS_REQUIRED = ['kind', 'x', 'y', 'size', 'color']
CANVAS_KEYS = ['kind', 'x', 'y', 'size', 'color', 'spin', 'pulse', 'label']
CANVAS_KEY_SENTENCE = '"kind", "x", "y", "size", "color", "spin", "pulse" and "label"'

# The page, in the order it is written. Nothing here comes from outside, and
# there is no prefers-reduced-motion block: the shapes keep moving even when the
# computer asks for less motion, because a page that looks dead is not a
# drawing.
CANVAS_STYLE = [
    '  html, body { margin: 0; padding: 0; height: 100%; background: #0b0f14; }',
    '  body { display: flex; align-items: center; justify-content: center; overflow: hidden; }',
    '  svg { width: 100vmin; height: 100vmin; display: block; }',
    '  .spin, .pulse { transform-origin: 0 0; }',
    '  .spin { animation-name: bowline-spin; animation-timing-function: linear;',
    '          animation-iteration-count: infinite; }',
    '  .pulse { animation-name: bowline-pulse; animation-timing-function: ease-in-out;',
    '           animation-iteration-count: infinite; animation-duration: 2.4s; }',
    '  @keyframes bowline-spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }',
    '  @keyframes bowline-pulse { 0% { transform: scale(1); } 50% { transform: scale(1.12); }',
    '                             100% { transform: scale(1); } }'
]

# The characters that would break the page if they went in as they are. The
# ampersand comes first, or the ones added after it would be escaped twice.
CANVAS_ESCAPES = [('&', '&amp;'), ('<', '&lt;'), ('>', '&gt;'), ('"', '&quot;')]


def canvas_escape(text):
    for pair in CANVAS_ESCAPES:
        text = text.replace(pair[0], pair[1])
    return text


def canvas_key_sentence(kind):
    if kind == 'text':
        return '"kind", "x", "y", "size", "color" and "label"'
    return '"kind", "x", "y", "size" and "color"'


def canvas_number(value, key, index, line):
    # x, y, size and spin are numbers. True and false are answers, not numbers.
    if is_condition(value) or isinstance(value, str) or is_collection(value):
        raise BowlineError(line, 'A shape\'s "' + key + '" is a number, and shape ' + str(index) + ' has ' +
                        describe_wrong(value) + '.')
    return value


def canvas_scaled(value, c, e):
    # value times c * 10^e, exactly, written the way every other number is.
    return show_number(dec_mul(to_decimal(value), make_decimal(c, e)))


def canvas_seconds(spin):
    # 360 degrees divided by the degrees per second, to four places. Bowline
    # does the division itself, so the duration is plain text and both
    # interpreters write the same digits instead of leaving it to the browser.
    value = to_decimal(spin)
    count = abs_int(value.c)
    if value.e <= 0:
        above = 360 * pow10(-value.e)
        below = count
    else:
        above = 360
        below = count * pow10(value.e)
    places = 10000
    scaled = (2 * above * places + below) // (2 * below)
    if scaled < 1:
        scaled = 1
    return show_number(make_decimal(scaled, -4))


def canvas_shapes(pieces, line):
    if not isinstance(pieces, list):
        raise BowlineError(line, '@canvas needs a list of shapes, and ' + what_it_is(pieces) + '.')
    if not pieces:
        raise BowlineError(line, '@canvas needs at least one shape, and that list is empty.')
    shapes = []
    for position in range(len(pieces)):
        shapes.append(canvas_shape(pieces[position], position + 1, line))
    return shapes


def canvas_shape(piece, index, line):
    where = 'shape ' + str(index)
    if not isinstance(piece, dict):
        raise BowlineError(line, 'Every shape in the list is a map, and ' + where + ' is ' +
                        describe_wrong(piece) + '.')
    if 'kind' not in piece:
        raise BowlineError(line, where + ' has no "kind". A shape\'s kind is circle, square, triangle, '
                        'ring or text.')
    kind = piece['kind']
    if not isinstance(kind, str):
        raise BowlineError(line, 'A shape\'s "kind" is text, and ' + where + ' has ' +
                        describe_wrong(kind) + '.')
    if kind not in CANVAS_KINDS:
        raise BowlineError(line, 'There is no shape kind "' + kind + '". The kinds are circle, square, '
                        'triangle, ring and text.')
    for key in CANVAS_REQUIRED:
        if key not in piece:
            raise BowlineError(line, where + ' has no "' + key + '". A shape needs ' +
                            canvas_key_sentence(kind) + '.')
    if kind == 'text' and 'label' not in piece:
        raise BowlineError(line, where + ' has no "label". A text shape needs ' +
                        canvas_key_sentence(kind) + '.')
    for key in piece:
        if key not in CANVAS_KEYS:
            raise BowlineError(line, where + ' has a key "' + key + '", and I don\'t know it. A shape\'s '
                            'keys are ' + CANVAS_KEY_SENTENCE + '.')
    if kind != 'text' and 'label' in piece:
        raise BowlineError(line, 'Only a text shape has a "label", and ' + where + ' is a ' + kind + '.')

    shape = {
        'kind': kind,
        'x': canvas_number(piece['x'], 'x', index, line),
        'y': canvas_number(piece['y'], 'y', index, line),
        'size': canvas_number(piece['size'], 'size', index, line),
        'color': piece['color'],
        'spin': None,
        'pulse': False,
        'label': None
    }
    if compare_numbers(shape['size'], 0) <= 0:
        raise BowlineError(line, 'A shape\'s "size" has to be more than zero, and ' + where + ' has ' +
                        show(shape['size']) + '.')
    if not isinstance(shape['color'], str):
        raise BowlineError(line, 'A shape\'s "color" is text, like "red" or "#ff8800", and ' + where +
                        ' has ' + describe_wrong(shape['color']) + '.')
    if 'spin' in piece:
        shape['spin'] = canvas_number(piece['spin'], 'spin', index, line)
        if is_zero(shape['spin']):
            raise BowlineError(line, 'A shape\'s "spin" is degrees per second, so ' + where + ' needs a '
                            'number that is not 0. Leave "spin" out for a shape that stays still.')
    if 'pulse' in piece:
        shape['pulse'] = piece['pulse']
        if not is_condition(shape['pulse']):
            raise BowlineError(line, 'A shape\'s "pulse" is true or false, and ' + where + ' has ' +
                            describe_wrong(shape['pulse']) + '.')
    if kind == 'text':
        shape['label'] = piece['label']
        if not isinstance(shape['label'], str):
            raise BowlineError(line, 'A text shape\'s "label" is text, and ' + where + ' has ' +
                            describe_wrong(shape['label']) + '.')
    return shape


def canvas_tag(shape):
    # One shape, drawn around the middle of its own little space: the group it
    # sits in has already been moved to x and y, so a shape at 0,0 is a shape
    # where you asked for it, and turning it turns it on its own centre.
    kind = shape['kind']
    color = canvas_escape(shape['color'])
    size = shape['size']
    if kind == 'circle':
        return '<circle cx="0" cy="0" r="' + canvas_scaled(size, 5, -1) + '" fill="' + color + '" />'
    if kind == 'square':
        half = canvas_scaled(size, 5, -1)
        return ('<rect x="-' + half + '" y="-' + half + '" width="' + show(size) + '" height="' +
                show(size) + '" fill="' + color + '" />')
    if kind == 'triangle':
        return ('<polygon points="0,-' + canvas_scaled(size, 577, -3) + ' -' + canvas_scaled(size, 5, -1) +
                ',' + canvas_scaled(size, 289, -3) + ' ' + canvas_scaled(size, 5, -1) + ',' +
                canvas_scaled(size, 289, -3) + '" fill="' + color + '" />')
    if kind == 'ring':
        return ('<circle cx="0" cy="0" r="' + canvas_scaled(size, 45, -2) + '" fill="none" stroke="' +
                color + '" stroke-width="' + canvas_scaled(size, 1, -1) + '" />')
    return ('<text x="0" y="0" text-anchor="middle" dominant-baseline="middle" '
            'font-family="sans-serif" font-size="' + show(size) + '" fill="' + color + '">' +
            canvas_escape(shape['label']) + '</text>')


def canvas_lines(shape):
    # The shape in its own groups: one that moves it to x and y, then one that
    # turns it, then one that breathes. A group per movement, because two CSS
    # animations that both set transform would overwrite each other.
    opens = ['<g transform="translate(' + show(shape['x']) + ' ' + show(shape['y']) + ')">']
    if shape['spin'] is not None:
        style = 'animation-duration: ' + canvas_seconds(shape['spin']) + 's'
        if is_negative(shape['spin']):
            style += '; animation-direction: reverse'
        opens.append('<g class="spin" style="' + style + '">')
    if shape['pulse']:
        opens.append('<g class="pulse">')
    lines = []
    for position in range(len(opens)):
        lines.append('  ' * (position + 1) + opens[position])
    lines.append('  ' * (len(opens) + 1) + canvas_tag(shape))
    for position in range(len(opens) - 1, -1, -1):
        lines.append('  ' * (position + 1) + '</g>')
    return lines


def canvas_page(shapes):
    # The whole page: one SVG on a dark background, with the shapes in it.
    lines = ['<!DOCTYPE html>',
             '<html lang="en">',
             '<head>',
             '<meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<title>Bowline drawing</title>',
             '<style>']
    lines.extend(CANVAS_STYLE)
    lines.extend(['</style>',
                  '</head>',
                  '<body>',
                  '<svg viewBox="0 0 1000 1000" xmlns="http://www.w3.org/2000/svg">',
                  '  <rect x="0" y="0" width="1000" height="1000" fill="#0b0f14" />'])
    for shape in shapes:
        lines.extend(canvas_lines(shape))
    lines.extend(['</svg>', '</body>', '</html>'])
    return '\n'.join(lines)


# ---------------------------------------------------------------------------
# @use: another file, as part of this program.
#
# A used file runs from its first line to its last, in a scope of its own, so
# nothing it declares lands in the program that used it. What it does leave
# behind is its ^ commands and its & routes, because those are the things a
# file gives away. A message from inside a used file names the file as well as
# the line, because a line number on its own would be a guess.
# ---------------------------------------------------------------------------

def resolve_use(state, target):
    if os.path.isabs(target):
        return os.path.normpath(target)
    return os.path.normpath(os.path.join(state['file_dir'], target))


def use_file(target, line, state):
    full = resolve_use(state, target)
    if full in state['using']:
        raise BowlineError(line, '"' + target + '" is already being used, so it would use itself. A '
                        'file can\'t be part of the program twice at the same time.')
    if full in state['used']:
        raise BowlineError(line, 'I already used "' + target + '" on line ' + str(state['used'][full]) +
                        '. A file is used once.')
    try:
        with open(full, 'r', encoding='utf-8', newline='') as handle:
            text = handle.read()
    except FileNotFoundError:
        raise BowlineError(line, 'I can\'t use "' + target + '": there is no such file here.')
    except OSError as error:
        raise BowlineError(line, 'I can\'t use "' + target + '": ' + error_reason(error))

    saved_file = CURRENT_FILE[0]
    saved_scopes = state['scopes']
    saved_func = state['func_name']
    saved_return = state['return_ok']
    saved_dir = state['file_dir']
    state['used'][full] = line
    state['using'].append(full)
    CURRENT_FILE[0] = target
    state['scopes'] = [{'vars': {}, 'lines': {}}]
    state['func_name'] = None
    state['return_ok'] = False
    state['file_dir'] = os.path.dirname(full)
    try:
        tree = build_tree(split_lines(text))
        exec_statements(tree['children'], state)
    finally:
        CURRENT_FILE[0] = saved_file
        state['scopes'] = saved_scopes
        state['func_name'] = saved_func
        state['return_ok'] = saved_return
        state['file_dir'] = saved_dir
        state['using'].pop()


# ---------------------------------------------------------------------------
# @get and @post: one request, one answer.
#
# The answer is a map with three keys: status (a number), headers (a map of
# text to text, names in lowercase and in alphabetical order, so both
# interpreters print the same thing) and body (text, read as UTF-8).
#
# A request reaches outside the program, so it goes through the same question
# as @run and @write. There is no answer to give back when the question is
# answered with no, and Bowline will not make one up: the line stops and says
# so.
# ---------------------------------------------------------------------------

HTTP_TIMEOUT = 30
HTTP_MAX_BODY = 10 * 1024 * 1024
HTTP_MAX_REDIRECTS = 5
BOWLINE_USER_AGENT = 'bowline/' + BOWLINE_VERSION


class NoRedirect(urllib.request.HTTPRedirectHandler):
    # Bowline follows redirects itself, so both interpreters follow the same
    # rules instead of each library's own.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def reach_message(url, reason):
    text = str(reason).lower()
    if ('name or service not known' in text or 'nodename nor servname' in text
            or 'getaddrinfo' in text or 'name resolution' in text or 'no address' in text):
        because = 'the name could not be looked up.'
    elif 'refused' in text:
        because = 'the connection was refused.'
    elif 'timed out' in text or 'timeout' in text:
        because = 'it took longer than ' + str(HTTP_TIMEOUT) + ' seconds, so I stopped waiting.'
    elif 'certificate' in text or 'ssl' in text or 'tls' in text:
        because = 'the secure connection failed.'
    elif 'unreachable' in text or 'network is down' in text:
        because = 'the network is not reachable.'
    else:
        because = 'the connection failed.'
    return 'I can\'t reach "' + url + '": ' + because


def normalise_headers(message):
    collected = {}
    for name, value in message.items():
        collected.setdefault(name.lower(), []).append(value)
    return {key: ', '.join(collected[key]) for key in sorted(collected)}


def read_capped(stream, line):
    data = stream.read(HTTP_MAX_BODY + 1)
    if len(data) > HTTP_MAX_BODY:
        raise BowlineError(line, 'The answer is bigger than 10 MB, so I stopped reading it.')
    return data


def http_once(method, url, kind, body, line, headers=None):
    request = urllib.request.Request(url, data=body, method=method)
    request.add_header('User-Agent', BOWLINE_USER_AGENT)
    for name in (headers or {}):
        request.add_header(name, headers[name])
    # One request, one connection: nothing is kept open afterwards, so a
    # program never waits on a socket it forgot about.
    request.add_header('Connection', 'close')
    if kind is not None:
        request.add_header('Content-Type', kind)
    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(request, timeout=HTTP_TIMEOUT) as response:
            return (response.status, normalise_headers(response.headers), read_capped(response, line))
    except urllib.error.HTTPError as error:
        return (error.code, normalise_headers(error.headers), read_capped(error, line))
    except urllib.error.URLError as error:
        raise BowlineError(line, reach_message(url, error.reason), kind='reach')
    except socket.timeout:
        raise BowlineError(line, 'I can\'t reach "' + url + '": it took longer than ' +
                        str(HTTP_TIMEOUT) + ' seconds, so I stopped waiting.', kind='reach')
    except OSError as error:
        raise BowlineError(line, reach_message(url, error), kind='reach')


def http_request(method, url, kind, body, line, state, headers=None, action=None, question=None,
                 quiet=False):
    if not (url.startswith('http://') or url.startswith('https://')):
        raise BowlineError(line, 'I can\'t fetch "' + url + '": a URL starts with http:// or https://.')
    if url.split('://', 1)[1].split('/')[0] == '':
        raise BowlineError(line, 'I can\'t fetch "' + url + '": there is no computer name in that URL.')

    if question is None:
        if method == 'POST':
            question = ['POST ' + url, 'with this body:', body]
        else:
            question = [method + ' ' + url]
    if action is None:
        action = 'send this request'
    if not quiet and not ask(action, question, state, line):
        raise BowlineError(line, 'The request was not sent, so there is no answer. Bowline won\'t make '
                        'one up.')

    current = url
    current_method = method
    current_kind = kind
    current_body = body.encode('utf-8') if body is not None else None
    for _ in range(HTTP_MAX_REDIRECTS + 1):
        status, reply_headers, data = http_once(current_method, current, current_kind, current_body,
                                                line, headers)
        headers = reply_headers
        if status in (301, 302, 303, 307, 308):
            place = headers.get('location')
            if place:
                current = urllib.parse.urljoin(current, place)
                if status == 303 or (status in (301, 302) and current_method == 'POST'):
                    current_method = 'GET'
                    current_body = None
                    current_kind = None
                continue
        return {
            'status': status,
            'headers': headers,
            'body': data.decode('utf-8', 'replace')
        }
    raise BowlineError(line, 'I stopped after ' + str(HTTP_MAX_REDIRECTS) + ' redirects: "' + url +
                    '" keeps sending me somewhere else.')


def run_command(command, line, state):
    # Run a shell command and show its output. A failure is never hidden.
    try:
        child = subprocess.Popen(command, shell=True, cwd=state['base_dir'],
                                 stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as error:
        raise BowlineError(line, 'I can\'t run that command: ' + str(error))

    stdout = b''
    stderr = b''
    while True:
        chunk = child.stdout.read(4096)
        if not chunk:
            break
        stdout += chunk
        state['io'].write(chunk.decode('utf-8', 'replace'))
    stderr = child.stderr.read()
    child.wait()

    text = stdout.decode('utf-8', 'replace')
    if text and not text.endswith('\n'):
        state['io'].write('\n')
    exit_code = child.returncode if child.returncode is not None else -1
    if exit_code != 0:
        message = 'the command failed (exit code ' + str(exit_code) + '): ' + command
        reason = stderr.decode('utf-8', 'replace').strip()
        if reason:
            message += '\n  ' + reason.replace('\n', '\n  ')
        raise BowlineError(line, message)


def short_reason(text):
    # The last few useful lines of an error message, so a wall of noise stays short.
    lines = [one.strip() for one in str(text or '').split('\n')]
    lines = [one for one in lines if one]
    if not lines:
        return ''
    if len(lines) > 4:
        return '... ' + ' / '.join(lines[-3:])
    return ' / '.join(lines)


def open_target_command_line(target, line, state):
    # The plain-terminal way to open something.
    if sys.platform == 'darwin':
        opener = ['open', target]
    elif os.name == 'nt':
        opener = ['cmd.exe', '/c', 'start', '', target]
    else:
        opener = ['xdg-open', target]

    try:
        child = subprocess.Popen(opener, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 cwd=state['base_dir'])
    except FileNotFoundError:
        raise BowlineError(line, 'I can\'t open anything on this computer: there is no "xdg-open" '
                        'or "termux-open" here. On Termux run: pkg install termux-tools')
    except OSError as error:
        raise BowlineError(line, 'I can\'t open "' + target + '": ' + str(error))

    stderr = child.stderr.read().decode('utf-8', 'replace')
    child.wait()
    if child.returncode == 0:
        return
    reason = short_reason(stderr)
    if reason:
        raise BowlineError(line, 'I couldn\'t open "' + target + '": ' + reason)
    raise BowlineError(line, 'I couldn\'t open "' + target + '" (it failed with exit code ' +
                    str(child.returncode) + ').')


def pause(seconds, line):
    amount = to_number(seconds)
    if math.isnan(amount) or math.isinf(amount):
        raise BowlineError(line, '@wait needs a normal number of seconds, like: @wait 2')
    time.sleep(max(0.0, amount))


def ask(action, lines, state, line):
    # With asking off, the answer is yes: the person asked for the program, so
    # the program runs. With asking on, say exactly what is about to happen and
    # wait for a clear yes.
    if not state['ask']:
        return True
    answer = state['io'].confirm({'action': action, 'lines': lines, 'line': line})
    if answer is None:
        state['io'].write_err('line ' + str(line) + ': nobody was there to answer, so I skipped it.\n')
        return False
    if answer is True:
        return True
    state['io'].write_err('line ' + str(line) + ": cancelled. I didn't " + action + '.\n')
    return False


# ---------------------------------------------------------------------------
# 4b. @serve: the built-in web server.
#
# It listens on 127.0.0.1 only, so only this computer can reach it. It serves
# index.html for /, and any other file inside the folder. Anything else is a
# 404, including a path that tries to climb out with ..: the server never says
# what is outside its folder.
# ---------------------------------------------------------------------------

MIME_TYPES = {
    '.html': 'text/html; charset=utf-8',
    '.htm': 'text/html; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
    '.json': 'application/json; charset=utf-8',
    '.txt': 'text/plain; charset=utf-8',
    '.md': 'text/plain; charset=utf-8',
    '.svg': 'image/svg+xml',
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.gif': 'image/gif',
    '.webp': 'image/webp',
    '.ico': 'image/x-icon',
    '.woff': 'font/woff',
    '.woff2': 'font/woff2',
    '.pdf': 'application/pdf'
}

NOT_FOUND_BODY = 'Bowline: 404. No such file in this folder.\n'
NOT_ALLOWED_BODY = 'Bowline: 405. That address does not answer this method.\n'
BAD_REQUEST_BODY = 'Bowline: 400. That request is not written the way a URL is.\n'
TOO_BIG_BODY = 'Bowline: 413. That request body is bigger than 1 MB, so I did not read it.\n'

# A request body is a message, not a download: 1 MB is plenty for a form or a
# piece of JSON, and anything bigger is refused instead of swallowed.
MAX_REQUEST_BODY = 1024 * 1024


class HttpProblem(Exception):
    # Something wrong with the request itself, answered with a 400. It is not a
    # Bowline error, because no line of the program is to blame.
    def __init__(self, message):
        Exception.__init__(self, message)
        self.message = message


def unquote_strict(text):
    # + is a space in a form, and %xx has to be a real escape. Anything else is
    # the client's mistake, not something to guess at.
    return urllib.parse.unquote(text.replace('+', ' '), errors='strict')


def parse_form(text):
    # ?a=1&b=two and a form body are the same shape: pairs, and the last one
    # wins when a name appears twice.
    result = {}
    if text == '':
        return result
    for pair in text.split('&'):
        if pair == '':
            continue
        if '=' in pair:
            name, value = pair.split('=', 1)
        else:
            name, value = pair, ''
        result[unquote_strict(name)] = unquote_strict(value)
    return result


def build_request(method, path_text, query, raw_headers, body_text):
    collected = {}
    for name, value in raw_headers.items():
        collected.setdefault(name.lower(), []).append(value)
    headers = {key: ', '.join(collected[key]) for key in sorted(collected)}
    request = {
        'method': method,
        'path': path_text,
        'query': query,
        'headers': headers,
        'body': body_text,
        'form': {}
    }
    kind = headers.get('content-type', '').split(';')[0].strip().lower()
    if kind == 'application/x-www-form-urlencoded':
        try:
            request['form'] = parse_form(body_text)
        except ValueError:
            raise HttpProblem('The form in the body is not written the way a form is.')
    if kind == 'application/json':
        try:
            request['json'] = read_json(body_text)
        except JsonProblem as problem:
            raise HttpProblem('The body is not JSON: ' + problem.message)
    return request


def any_route_for(state, path_text):
    for key in state['routes']:
        if key.split(' ', 1)[1] == path_text:
            return True
    return False


def file_inside(root, target):
    # The real path of a file inside root, or None. This is where a request for
    # ../secret is refused: the resolved file has to sit under root.
    if not target.startswith('/') or '\x00' in target:
        return None
    kept = []
    for piece in target.split('/'):
        if piece == '' or piece == '.':
            continue
        if piece == '..':
            return None
        if '\\' in piece:
            return None
        kept.append(piece)
    if not kept:
        kept.append('index.html')
    elif target.endswith('/'):
        kept.append('index.html')
    wanted = os.path.join(root, *kept)
    try:
        real = os.path.realpath(wanted)
        real_root = os.path.realpath(root)
    except OSError:
        return None
    if real != real_root and not real.startswith(real_root + os.sep):
        return None
    if not os.path.isfile(real):
        return None
    return real


def serve_folder(port, folder, line, state):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from urllib.parse import unquote

    root = resolve_path(state, folder)
    if not os.path.exists(root):
        raise BowlineError(line, 'I can\'t serve "' + folder + '": there is no folder called "' +
                        folder + '" here.')
    if not os.path.isdir(root):
        raise BowlineError(line, 'I can\'t serve "' + folder + '": that is a file, not a folder.')

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'
        server_version = 'Bowline'

        def log_message(self, fmt, *args):
            pass  # Bowline prints its own one-line record of each request

        def do_GET(self):
            self.answer('GET')

        def do_HEAD(self):
            self.answer('HEAD')

        def do_POST(self):
            self.answer('POST')

        def do_PUT(self):
            self.answer('PUT')

        def do_DELETE(self):
            self.answer('DELETE')

        def do_PATCH(self):
            self.answer('PATCH')

        def do_OPTIONS(self):
            self.answer('OPTIONS')

        def answer(self, method):
            raw = self.path or '/'
            pieces = raw.split('?', 1)
            cut = pieces[0].split('#')[0]
            query_text = pieces[1].split('#')[0] if len(pieces) > 1 else ''
            try:
                target = unquote(cut, errors='strict')
            except Exception:
                self.send_body(method, cut, 404, 'text/plain; charset=utf-8', NOT_FOUND_BODY)
                return
            try:
                query = parse_form(query_text)
            except ValueError:
                self.send_body(method, cut, 400, 'text/plain; charset=utf-8', BAD_REQUEST_BODY)
                return

            # The body, if there is one, read once and given to the program.
            body_text = ''
            length = self.headers.get('Content-Length')
            if length is not None:
                try:
                    amount = int(length)
                except ValueError:
                    amount = -1
                if amount < 0:
                    self.send_body(method, cut, 400, 'text/plain; charset=utf-8', BAD_REQUEST_BODY)
                    return
                if amount > MAX_REQUEST_BODY:
                    self.send_body(method, cut, 413, 'text/plain; charset=utf-8', TOO_BIG_BODY)
                    return
                body_text = self.rfile.read(amount).decode('utf-8', 'replace')

            try:
                request = build_request(method, target, query, self.headers, body_text)
            except HttpProblem as problem:
                self.send_body(method, cut, 400, 'text/plain; charset=utf-8',
                               'Bowline: 400. ' + problem.message + '\n')
                return

            # A route answers first. HEAD asks the GET route and leaves the body
            # behind, which is what HEAD means everywhere else.
            route = state['routes'].get(method + ' ' + target)
            if route is None and method == 'HEAD':
                route = state['routes'].get('GET ' + target)
            if route is not None:
                try:
                    status, kind, text = run_route(route, request, route['line'], state)
                except BowlineError as error:
                    state['io'].write_err(error.message + '\n')
                    self.send_body(method, cut, 500, 'text/plain; charset=utf-8',
                                   'Bowline: ' + error.message + '\n')
                    return
                self.send_body(method, cut, status, kind, text)
                return

            if method != 'GET' and method != 'HEAD':
                self.send_body(method, cut, 405, 'text/plain; charset=utf-8', NOT_ALLOWED_BODY)
                return
            if any_route_for(state, target):
                self.send_body(method, cut, 405, 'text/plain; charset=utf-8', NOT_ALLOWED_BODY)
                return
            found = file_inside(root, target)
            if found is None:
                self.send_body(method, cut, 404, 'text/plain; charset=utf-8', NOT_FOUND_BODY)
                return
            try:
                with open(found, 'rb') as handle:
                    body = handle.read()
            except OSError:
                self.send_body(method, cut, 404, 'text/plain; charset=utf-8', NOT_FOUND_BODY)
                return
            kind = MIME_TYPES.get(os.path.splitext(found)[1].lower(), 'application/octet-stream')
            self.send_body(method, cut, 200, kind, body)

        def send_body(self, method, target, status, kind, body):
            if isinstance(body, str):
                data = body.encode('utf-8')
            else:
                data = body
            self.send_response_only(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Connection', 'close')
            self.end_headers()
            if method != 'HEAD':
                self.wfile.write(data)
            state['io'].write(method + ' ' + target + ' -> ' + str(status) + '\n')

    try:
        server = HTTPServer(('127.0.0.1', port), Handler)
    except OSError as error:
        if error.errno == errno.EADDRINUSE:
            raise BowlineError(line, 'Port ' + str(port) + ' is already being used by something else. Try '
                            'another port, like: @serve ' + str(port + 1) + ' "' + folder + '"')
        if error.errno == errno.EACCES:
            raise BowlineError(line, 'Port ' + str(port) + ' is not allowed for this user. Try a port above '
                            '1024, like: @serve 8080 "' + folder + '"')
        raise BowlineError(line, 'I can\'t serve "' + folder + '" on port ' + str(port) + ': ' + str(error))

    # One request at a time, in the same thread as the program. A Bowline
    # program is one careful thing happening after another, and two requests
    # at once would be two of them at once.
    server.timeout = 0.2
    state['io'].write('Bowline is serving ' + folder + ' at http://localhost:' + str(port) + '\n')

    def stop():
        state['stop_requested'] = True

    state['stop_server'] = stop
    if state['io'].serve_start:
        state['io'].serve_start({'port': port, 'folder': folder})
    try:
        while not state['stop_requested']:
            server.handle_request()
    except KeyboardInterrupt:
        state['stop_requested'] = True
    finally:
        try:
            server.server_close()
        except OSError:
            pass
        if state['io'].serve_stop:
            state['io'].serve_stop()
    raise BowlineStop()


# ---------------------------------------------------------------------------
# 4c. HIDDEN MESSAGES: ?send turns a message into a code, and ?receive turns
#     the code back into the message.
#
#     A code is unreadable in the file. The words are not written down anywhere
#     in it: they are numbers, and the numbers only become letters when the file
#     runs. So somebody who opens the file sees a line of letters and digits and
#     nothing else.
#
#     What it is for, and what it is not: this hides a message from a person
#     reading the file. It is not protection against a person who has Bowline.
#     With no password, the language itself is what opens the code, so anybody
#     who can run the file can read the message, and anybody who has Bowline
#     can run the code. The code is base64 with a header, so any base64 tool
#     opens it as well. With a password the code needs that password, but the
#     lock is a small homemade one, not the kind a bank would use.
#
#     Everything below is plain arithmetic on whole numbers, written out step by
#     step, because bowline.js has to do exactly the same steps and give back
#     exactly the same code. Nothing here depends on a library.
#
#     A code looks like this, and it is one line with no spaces in it, so it can
#     go in a chat message and come back whole. This is what ?send "meet me at
#     seven" prints:
#
#         bl1-AQBtZWV0IG1lIGF0IHNldmVuk3FeeQ==
#
#     The bytes, in order:
#         1  the version of the code, so a newer Bowline can say so
#         2  whether a password was used
#         3  the message itself, as UTF-8, or that with a password over it
#         4  four bytes of a check, so a code with a mistake in it says so
# ---------------------------------------------------------------------------

# The characters a code is made of, in base64 order. All of them are safe in a
# chat message and none of them is a quote or a space.
CODE_CHARS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
# Every code starts with this, so something that is not a code can say so, and
# so ?send can say when it has been handed one by mistake.
CODE_HEAD = 'bl1-'
CODE_VERSION = 1
# The whitespace a code may have around it, and nothing else.
CODE_SPACE = ' \t\r\n'
# The numbers the hash starts from. They are the FNV-1a constants.
FNV_START = 0x811C9DC5
FNV_STEP = 0x01000193
# What a password adds to the hash, so the mark on a message and the key of the
# lock are not the same number.
MAC_START = 0x5BD1E995
# A key of zero would never move, so a password that hashes to zero gets this.
NOT_ZERO = 0x9E3779B9
MASK32 = 0xFFFFFFFF
# The one line ?receive shows when a code has a password and the line did not
# give one. The password is typed after it, and what is typed is not shown.
PASSWORD_ASK = 'This code has a password on it. Type it and press Enter:'
# Said when the code needs a password and there is no keyboard to read it from.
NO_KEYBOARD = 'This code needs a password, and there was nothing to read it from.'
# Said when the password, from the quotes or from the keyboard, does not open it.
WRONG_PASSWORD = ('That password does not open this code. Check the password, or ask for the code '
                  'again.')


def hash32(data, start):
    # FNV-1a in 32 bits: one multiply and one exclusive-or per byte. Short
    # enough to read, and the same in any language that has 32-bit numbers.
    value = start & MASK32
    for byte in data:
        value = ((value ^ byte) * FNV_STEP) & MASK32
    return value


def step32(value):
    # xorshift32: three shifts, three exclusive-ors. It walks through numbers in
    # an order that does not repeat for a very long time, which is what turns a
    # password into a stream of bytes.
    value = (value ^ (value << 13)) & MASK32
    value = value ^ (value >> 17)
    value = (value ^ (value << 5)) & MASK32
    return value


def text_bytes(text, line):
    # Text as the bytes of a code, in UTF-8, so Arabic and emoji travel too.
    try:
        return list(text.encode('utf-8'))
    except UnicodeEncodeError:
        raise BowlineError(line, 'This text has half of a character pair in it, so I can\'t make a code '
                        'from it.')


def bytes_text(data, line):
    # The bytes back as text, or a plain sentence when they are not text.
    try:
        return bytes(data).decode('utf-8')
    except UnicodeDecodeError:
        raise BowlineError(line, 'This code is damaged: the message inside it is not text I can read.')


def password_key(password, line):
    # A password becomes one number, and that number is both the lock and the
    # mark on the message, so a wrong password is caught instead of printed.
    data = text_bytes(password, line)
    if not data:
        raise BowlineError(line, 'A password can\'t be empty. Leave it off, or write one in quotes.')
    key = hash32(data, FNV_START)
    if key == 0:
        key = NOT_ZERO
    return key


def base64_text(data):
    # Bytes as the characters of a code, three bytes to four characters, with
    # "=" where the last group is short.
    out = []
    place = 0
    while place < len(data):
        first = data[place]
        second = data[place + 1] if place + 1 < len(data) else 0
        third = data[place + 2] if place + 2 < len(data) else 0
        out.append(CODE_CHARS[first >> 2])
        out.append(CODE_CHARS[((first & 3) << 4) | (second >> 4)])
        out.append(CODE_CHARS[((second & 15) << 2) | (third >> 6)] if place + 1 < len(data) else '=')
        out.append(CODE_CHARS[third & 63] if place + 2 < len(data) else '=')
        place += 3
    return ''.join(out)


def base64_bytes(text, line):
    # The characters of a code back as bytes. Anything that is not a group of
    # four code characters is a mistake in the code, said plainly.
    problem = ('This code is damaged: it is not the shape ?send prints. Copy it again, whole, with no '
               'spaces in it.')
    if len(text) == 0 or len(text) % 4 != 0:
        raise BowlineError(line, problem)
    out = []
    place = 0
    while place < len(text):
        group = text[place:place + 4]
        if group.endswith('=='):
            padding = 2
        elif group.endswith('='):
            padding = 1
        else:
            padding = 0
        if padding and place + 4 != len(text):
            raise BowlineError(line, problem)
        body = group[:4 - padding]
        if len(body) < 2:
            raise BowlineError(line, problem)
        values = []
        for character in body:
            spot = CODE_CHARS.find(character)
            if spot < 0:
                raise BowlineError(line, problem)
            values.append(spot)
        # The bits a short group leaves over are zero in a code ?send made. A
        # character that changes them changes nothing in the message, so the
        # code would still open: say it is damaged instead.
        if padding == 2 and values[1] & 15:
            raise BowlineError(line, problem)
        if padding == 1 and values[2] & 3:
            raise BowlineError(line, problem)
        out.append((values[0] << 2) | (values[1] >> 4))
        if len(values) > 2:
            out.append(((values[1] & 15) << 4) | (values[2] >> 2))
        if len(values) > 3:
            out.append(((values[2] & 3) << 6) | values[3])
        place += 4
    return out


def four_bytes(value):
    return [(value >> 24) & 255, (value >> 16) & 255, (value >> 8) & 255, value & 255]


def hidden_code(message, password, line):
    # ?send: the message as one line of code.
    if message.strip(CODE_SPACE).startswith(CODE_HEAD):
        raise BowlineError(line, 'That is already a code, so it goes to ?receive, like: ?receive "the '
                        'code". ?send is for the message itself.')
    data = text_bytes(message, line)
    if password is None:
        flags = 0
        body = data
    else:
        flags = 1
        key = password_key(password, line)
        # A mark on the message itself, so the wrong password is caught after
        # the code is opened instead of being printed as garbage.
        body = four_bytes(hash32(data, key ^ MAC_START)) + data
        stream = key
        for place in range(len(body)):
            stream = step32(stream)
            body[place] = body[place] ^ ((stream >> 24) & 255)
    payload = [CODE_VERSION, flags] + body
    payload = payload + four_bytes(hash32(payload, FNV_START))
    return CODE_HEAD + base64_text(payload)


def read_code(code, line):
    # ?receive, the first half: everything about a code that can be checked
    # without a password. A damaged code is turned away here, before anybody is
    # asked to type anything. Gives back whether the code has a password on it,
    # and its body, still locked.
    text = code.strip(CODE_SPACE)
    if not text:
        raise BowlineError(line, '?receive needs a code, and this is empty.')
    if not text.startswith(CODE_HEAD):
        raise BowlineError(line, 'That is not a code, so it goes to ?send first, like: ?send "the message". '
                        '?receive is for the code ?send prints, and a code starts with "' + CODE_HEAD + '".')
    for character in text:
        if character in CODE_SPACE:
            raise BowlineError(line, 'A code is one line with no spaces in it. Copy it again, whole.')
    payload = base64_bytes(text[len(CODE_HEAD):], line)
    if len(payload) < 6:
        raise BowlineError(line, 'This code is damaged: there is no message in it.')
    if payload[-4:] != four_bytes(hash32(payload[:-4], FNV_START)):
        raise BowlineError(line, 'This code is damaged: the check at the end of it does not match. Copy '
                        'it again, whole, with no spaces in it.')
    if payload[0] != CODE_VERSION:
        raise BowlineError(line, 'This code was made by a different version of Bowline. Update Bowline, or '
                        'ask for the code again.')
    flags = payload[1]
    if flags != 0 and flags != 1:
        raise BowlineError(line, 'This code is damaged: I don\'t know what kind of code it is.')
    return flags, payload[2:-4]


def ask_password(state, line):
    # Ask for the password on the terminal and read one line from the keyboard.
    # What is typed is not echoed, so the password stays off the screen. When
    # there is no keyboard to read from, say so on this line and stop: a
    # program that waits for a keypress nobody can give teaches nobody
    # anything.
    reader = getattr(state['io'], 'read_password', None)
    typed = reader(PASSWORD_ASK) if reader is not None else None
    if typed is None:
        raise BowlineError(line, NO_KEYBOARD)
    if typed == '':
        # Enter on its own is no password, so it cannot open the code.
        raise BowlineError(line, WRONG_PASSWORD)
    return typed


def hidden_message(flags, body, password, line):
    # ?receive, the second half: the message back out of the code, now that the
    # password is in hand, or a plain sentence saying what is wrong.
    if flags == 1 and password is None:
        raise BowlineError(line, 'This code has a password on it. Give the password too, like: ?receive '
                        '"the code" "the password"')
    if flags == 0 and password is not None:
        raise BowlineError(line, 'This code has no password on it. Give it on its own, like: ?receive "the '
                        'code"')
    if flags == 0:
        return bytes_text(body, line)
    key = password_key(password, line)
    stream = key
    clear = []
    for byte in body:
        stream = step32(stream)
        clear.append(byte ^ ((stream >> 24) & 255))
    if len(clear) < 4:
        raise BowlineError(line, 'This code is damaged: there is no message in it.')
    if clear[:4] != four_bytes(hash32(clear[4:], key ^ MAC_START)):
        raise BowlineError(line, WRONG_PASSWORD)
    return bytes_text(clear[4:], line)


# ---------------------------------------------------------------------------
# 5. THE RUNNER: one line at a time, stop at the first mistake.
# ---------------------------------------------------------------------------

def split_lines(text):
    # The same three line endings bowline.js splits on, so line numbers match.
    lines = re.split(r'\r\n|\r|\n', text)
    if lines and lines[-1] == '':
        lines.pop()
    return lines


def new_state(options):
    return {
        'scopes': [{'vars': {}, 'lines': {}}],
        'funcs': {},
        'seen': {},
        'ask': options.get('ask') is True,
        'io': options['io'],
        'base_dir': options.get('base_dir'),
        'depth': 0,
        'func_name': None,
        'current_line': 0,
        'stop_server': None,
        'stop_requested': False,
        'routes': {},
        'docs': {},
        'trace': None,
        'used': {},
        'using': [],
        'file_dir': options.get('base_dir'),
        'main_name': options.get('main_name'),
        'return_ok': False,
        'laptop': options.get('laptop')
    }


def run_program(text, options):
    # Run program text. Everything that runs a program comes through here, so a
    # file, a line typed at the prompt, a job from the inbox and a host program
    # using the package all behave the same way.
    io = options['io']
    state = new_state(options)
    state['file_dir'] = options.get('file_dir') or options.get('base_dir')
    state['main_name'] = options.get('main_name') or '<text>'
    if options.get('using_path'):
        state['using'].append(options['using_path'])

    if state['ask']:
        io.write_err("Bowline: asking is on, so I will stop before @run, @write, @canvas, @open, "
                     "@get, @post, @use, @listen, @answer, @watch and @laptop, and wait for a y.\n")

    if (state['laptop'] or {}).get('folder'):
        io.write_err('Bowline: an @laptop block goes through the Bowline app, and its inbox is ' +
                     str(state['laptop'].get('folder')) + '.\n')

    on_ready = options.get('on_ready')
    if on_ready:
        def stop():
            state['stop_requested'] = True
            if state['stop_server']:
                state['stop_server']()
        on_ready({'stop': stop})

    try:
        tree = build_tree(split_lines(text))
        exec_statements(tree['children'], state)
    except BowlineStop:
        io.write('Bowline stopped serving.\n')
        return 0
    except BowlineError as error:
        io.write_err(error.message + '\n')
        return 1
    except RecursionError:
        io.write_err('line ' + str(state['current_line']) + ': that line is too complicated for me.\n')
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


def run_source(text, options):
    # Program text, as an editor or a host program has it. Its relative paths
    # start in base_dir, and it has no file of its own.
    settings = dict(options)
    settings.setdefault('main_name', '<text>')
    return run_program(text, settings)


def run_file(file_path, options):
    # Run a whole file. Return 0 when it finished, 1 when it stopped, 2 when
    # the file itself could not be read.
    io = options['io']
    try:
        with open(file_path, 'r', encoding='utf-8', newline='') as handle:
            text = handle.read()
    except FileNotFoundError:
        io.write_err('Bowline: I can\'t find the file "' + file_path + '".\n')
        return 2
    except OSError as error:
        io.write_err("Bowline: I can't read that file (" + str(error) + ').\n')
        return 2
    settings = dict(options)
    settings['file_dir'] = os.path.dirname(os.path.abspath(file_path))
    settings['main_name'] = os.path.basename(file_path)
    settings['using_path'] = os.path.abspath(file_path)
    return run_program(text, settings)


USAGE = '''Bowline - a small language that wants you to be careful.

  bowline hello.bow              run a file
  bowline --laptop inbox F f.bow send @laptop blocks through the app inbox at F
  bowline --ask hello.bow        run it stopping to ask before @run, @write,
                                 @canvas, @open, @get, @post and @use
  python3 bowline.py hello.bow   the same thing, without the launcher

  Bowline does what the program says. Asking is off unless you pass --ask.

A .bow file has one statement per line. A sigil starts each one:

  ~   ties a name to a value     ~ name : text = "Sofa"
  >   sends a value out          > "hello " + name
  @   calls the machine          @run "echo hi"
  @laptop ... @laptopstop        the lines between them run on the laptop, exactly as written
  ?   decides                    ? age > 12 { ... }
  !   the other path             ! { ... }
  *   repeats                    * 3 { ... } or * x < 10 { ... }
  ^   defines a command          ^ double(n : number) : number { ... }
  <   gives a value back         < n * 2
  %   walks through a collection % note in notes { ... }
  &   answers one address        & "GET" "/notes" (request : map) { ... }

  ~ age : number = 13
  age = 14
  > age + 1
  ? age > 12 {
    > "older than twelve"
  }
  ! {
    > "twelve or younger"
  }
  * age > 0 {
    > age
    age = age - 1
  }
  ~ notes : list = list("a", "b")
  notes = add(notes, "c")
  > at(notes, 0)
  ~ person : map = map("name", "Sofa")
  > random(6)
  ~ clock : map = now()
  > at(clock, "time")
  ~ parts : list = split("one two three", " ")
  > join(parts, "-")
  > trim("  padded  ")
  ~ word : text = tojson(person)
  ~ back : map = fromjson(word)
  % note in notes {
    > note
  }
  @laptop
  dir
  @laptopstop
  @write "note.txt" "hello"
  ~ note : text = @read "note.txt"
  ~ lines : list = @lines "note.txt"
  ~ dot : map = map("kind", "circle", "x", 500, "y", 500, "size", 300, "color", "red")
  @canvas "art.html" list(dot)
  ~ res : map = @get "https://example.com"
  @use "lib.bow"
  @serve 8080 "site"

  @try {
    ~ answer : map = @post bot "sendMessage" map("chat_id", 1, "text", "hi")
  }
  if it fails as problem {
    > "that did not go: " + at(problem, "message")
  }
  ~ key : secret = @secret "tg.key"
  ~ bot : connector = telegram(key)
  ~ sent : map = @answer bot message "hello back"
  @watch telegram bot as message {
    @answer bot message "you said: " + at(message, "text")
  }
  @watch file "notes.txt" as change {
    > "it changed"
  }
  @watch web "https://example.com/status" as answer every 30 {
    > at(answer, "body")
  }
  # this is a comment

> and < mean two things each, and where they are decides which: at the start
of a statement > shows a value and < gives one back; inside a value > is
greater than and < is less than. ! is the otherwise block at the start of a
line and "not" inside a value. * repeats at the start of a line and
multiplies inside a value. A * is a count when a whole number follows it, and
a loop when true or false does: * 3 { ... } runs three times, * n < 10 { ... }
asks n < 10 again before every pass. A loop that never ends is stopped after a
million passes.

The types are text, number, truth (true and false), list, map, secret and
connector. A secret is a token read from a file with @secret, and it has no way
to be shown, joined or written: it goes to a connector and nowhere else. A
connector is where a service is and which token it takes: telegram(key),
discord(key), or service(address, key) for anything that answers over HTTP.
@watch runs a block of lines when something happens, and the header says what
is watched and what the arrival is called. A list asks
for things with a number, a map with text, and neither is ever changed in
place: add, put and drop give back a new one. A list or a map shows as its
JSON, and tojson and fromjson are the same text in both directions.

A laptop block is not Bowline: every line between @laptop and @laptopstop is a
command for the laptop, run exactly as it was written, in the laptop's own
shell, and a line that fails stops the run on its own line. Nothing outside the
block ever reaches the laptop, and nothing reaches it without the Bowline app:
the interpreter hands each line to the app, the app runs it, and the answer
comes back. If the app is closed it is opened; if it is not installed the run
stops and says how to get it.

Rules: a name must be declared with ~ before you use it, a declaration needs a
type, types never mix, text joins only with text, numbers add only to numbers,
comparisons need && || and ! (never and, or, not), nothing is ever rounded
quietly, and nothing is done to the computer or the network without saying what
it is first.

Asking is off by default: the program does what it says. --ask turns it on, and
a file can never turn it on or off by itself.'''


# ---------------------------------------------------------------------------
# A plain-terminal host: reads y/n and passwords from the keyboard, prints to
# stdout.
# ---------------------------------------------------------------------------

def read_hidden_line():
    # One line from the keyboard with what is typed kept off the screen, so a
    # password never shows up in the output. None when the input has ended.
    stream = sys.stdin
    if stream is None:
        return None
    if not stream.isatty():
        # Piped input is not shown on the screen, so there is nothing to turn
        # off. A line that never comes is None, not a wait that never ends.
        line = stream.readline()
        return None if line == '' else line.rstrip('\r\n')
    if os.name == 'nt':
        return read_hidden_windows()
    try:
        import termios
        handle = stream.fileno()
        saved = termios.tcgetattr(handle)
    except (ImportError, OSError, ValueError):
        # A terminal that cannot be made quiet: read the line as it comes
        # rather than stop.
        line = stream.readline()
        return None if line == '' else line.rstrip('\r\n')
    quiet = termios.tcgetattr(handle)
    quiet[3] = quiet[3] & ~termios.ECHO
    termios.tcsetattr(handle, termios.TCSADRAIN, quiet)
    try:
        line = stream.readline()
    finally:
        termios.tcsetattr(handle, termios.TCSADRAIN, saved)
    return None if line == '' else line.rstrip('\r\n')


def read_hidden_windows():
    # The same on Windows, a character at a time, with nothing shown.
    import msvcrt
    typed = []
    while True:
        character = msvcrt.getwch()
        if character in ('\r', '\n'):
            return ''.join(typed)
        if character == '\x03':
            raise KeyboardInterrupt()
        if character == '\x1a':
            return None
        if character in ('\x00', '\xe0'):
            msvcrt.getwch()  # the second half of an arrow or a function key
            continue
        if character == '\x08':
            if typed:
                typed.pop()
            continue
        typed.append(character)


class TerminalIO(object):
    def __init__(self):
        self.serve_start = None
        self.serve_stop = None

    def write(self, text):
        sys.stdout.write(text)
        sys.stdout.flush()

    def write_err(self, text):
        sys.stderr.write(text)
        sys.stderr.flush()

    def confirm(self, request):
        sys.stdout.write('line ' + str(request['line']) + ': Bowline wants to ' + request['action'] + '\n')
        for one in request['lines']:
            sys.stdout.write('  ' + one + '\n')
        sys.stdout.write('Type y to do it, anything else to skip: ')
        sys.stdout.flush()
        answer = sys.stdin.readline()
        if answer == '':
            return None
        return answer.strip().lower() in YES

    def read_password(self, prompt):
        # The prompt goes out first, on its own line, and the typing after it is
        # not shown. None when there is nothing to read, so the caller can say
        # so and stop instead of waiting forever.
        self.write(prompt)
        try:
            return read_hidden_line()
        finally:
            self.write('\n')

    def open_target(self, target, line, state):
        return open_target_command_line(target, line, state)


def main(argv):
    # Ctrl+C has to stop a running @serve. A shell can start a program with
    # SIGINT ignored, so put the ordinary handler back and let Ctrl+C raise
    # KeyboardInterrupt the way it normally would.
    try:
        signal.signal(signal.SIGINT, signal.default_int_handler)
    except (ValueError, OSError):
        pass

    args = argv[1:]
    ask_questions = False
    file_path = None
    laptop_way = None
    pending = 0

    for arg in args:
        if pending == 1:
            # --laptop says which inbox the app is watching. It is never "run it
            # here": the app is the only thing that runs a line on the laptop.
            if arg.lower() == 'here':
                sys.stderr.write('Bowline: --laptop here is gone. An @laptop block always runs through '
                                 'the Bowline app, which is the only thing that runs a command on the '
                                 'laptop.\n')
                return 2
            if arg.lower() == 'inbox':
                pending = 2
                continue
            sys.stderr.write('Bowline: --laptop takes "inbox FOLDER".\n')
            return 2
        if pending == 2:
            laptop_way = {'folder': os.path.abspath(os.path.expanduser(arg))}
            pending = 0
            continue
        if arg == '--laptop':
            pending = 1
        elif arg == '--ask':
            ask_questions = True
        elif arg == '--trust':
            sys.stderr.write('Bowline: --trust is gone. Bowline does not ask unless you pass --ask.\n')
            return 2
        elif arg in ('-h', '--help', 'help'):
            sys.stdout.write(USAGE + '\n')
            return 0
        elif arg.startswith('-'):
            sys.stderr.write('Bowline: I don\'t know the option "' + arg + '".\n')
            return 2
        elif file_path is None:
            file_path = arg
        else:
            sys.stderr.write('Bowline: one file at a time, please.\n')
            return 2

    if pending:
        sys.stderr.write('Bowline: --laptop needs a word after it: "inbox FOLDER".\n')
        return 2

    if file_path is None:
        sys.stderr.write(USAGE + '\n')
        return 2

    try:
        return run_file(file_path, {
            'io': TerminalIO(),
            'ask': ask_questions,
            'base_dir': os.getcwd(),
            'laptop': laptop_way
        })
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    sys.exit(main(sys.argv))
