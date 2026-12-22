# Contributing to Bowline

Bowline is a small language, and the rules that make it strict are the point of
it. Bug reports are welcome, including the awkward ones: a message that
confuses you is a bug.

## Reporting a bug

Open an issue with the bug template (`.github/ISSUE_TEMPLATE/bug_report.md`).
One bug per issue. Include:

- the version, from `bowline --version`;
- the smallest program that shows it, pasted as text, not a screenshot;
- what you expected and what happened, word for word if it is a message;
- your operating system, and whether you ran it from the package, the VS Code
  extension or the playground.

If you are not sure it is a bug, open the issue anyway and say so.

## Changing the code

- Open an issue first for anything bigger than a typo or a message, so the
  shape of the change is agreed before you write it.
- There are two interpreters and they must agree: `bowline_language/bowline.py`
  in Python, and `bowline.js` in JavaScript, which runs inside the VS Code
  extension and the playground. Same grammar, same rules, same messages, word
  for word. A change to one needs the same change in the other, and the tests
  below run against the Python one.
- No new dependencies. Bowline uses the Python standard library and nothing
  else, and a program cannot install anything.
- A program that touches the computer is a sigil with a name (`@write`,
  `@run`, `@get`, `@serve` and the rest), and the question before it is turned
  on by `--ask`. Do not add a way for a file to answer its own question.

## Running it from a checkout

```
python3 -m bowline_language.cli hello.bow
python3 -m bowline_language.cli --version
python3 -m bowline_language.cli --ask control.bow
```

The examples are in `bowline_language/examples/`. `tests.bow` is the language
testing itself with `@test`:

```
python3 -m bowline_language.cli bowline_language/examples/tests.bow
```

## The tests

```
python3 -m unittest discover -s tests -v
```

These run the interpreter over small programs and check what it prints, so a
change that breaks a message fails here before it reaches anyone. GitHub Actions
runs the same command on every push and pull request.

## Licence

By contributing you agree that your contribution is under the MIT licence, the
same as the rest of Bowline. See `LICENSE`.
