# Changelog

Bowline is published as `bowline-language` on PyPI. 4.4.0 was the first
version published there, so this file starts at 4.4.0; the versions before it
were never published and are not listed. Dates are the PyPI upload dates, and
every line below is read from the release notes that shipped with that
version.

## 4.8.0 - 22 December 2026

- `@laptop` and `@laptopstop`: every line between them is a command for the
  laptop, run exactly as written, in the laptop's own shell, in the folder of
  the `.bow` file. Each line is printed before it runs, its output comes back as
  it arrives, and a line that fails stops the run on its own line with its exit
  code. Nothing outside the block reaches the laptop.
- A missing `@laptopstop`, a second `@laptop` inside one, an empty block, and
  anything written after either word are mistakes, each with a sentence that
  says what to change.
- `--ask` stops once before a block and shows every line it is about to run; a
  `.bow` file still cannot turn that off, and asking is off by default.
- `--laptop inbox <folder>`, and `:laptop inbox` in the shell, send the lines
  through the Bowline app's inbox instead, for a Bowline that is not running on
  the laptop: the app runs each `.job` file it finds and writes the answer back
  as a `.out` file. If the app is not open, the run says so.
- `python -m bowline_language file.bow` works, for the Windows install where
  `bowline.exe` lands in a folder the `PATH` does not have. The editor asks
  Python where the package is instead of asking which folder it is in.
- New example: `laptop.bow`.

## 4.7.3 - 22 December 2026

- The description on the package page now says which site is the official one,
  https://bowline.pages.dev, and that the unrelated project at bowline.sh is
  not this one. The code is the same as 4.7.2.

## 4.7.2 - 22 December 2026

- The package metadata now links out: Homepage, Source and Marketplace show on
  the package page.
- The author on the package and in the licence is Da7e.
- Two examples greet "Sam" instead of a name of the author's.

## 4.7.1 - 21 December 2026

- **Run this file inside VS Code** runs the app's own `bowline.py` in a
  terminal, and falls back to the interpreter inside the extension, which is
  the 4.4.0 one, when there is no Python 3.
- `every.bow` and `background.bow` use `ticks` instead of `count`, which is a
  command the language already has.
- `bowline --background file.bow` looks in the folder you are in first, and its
  message names both folders it looked in.

## 4.7.0 - 21 December 2026

- `@test`, `@retry`, `@every`, `@cron`, `@queue`, `@log`, `@env`, `@doc` and
  `@trace`.
- Default parameter values: `^ greet(who : text, greeting : text = "hello")`.
- Ten new examples: `tests.bow`, `retry.bow`, `every.bow`, `cron.bow`,
  `queue.bow`, `log.bow`, `defaults.bow`, `env.bow`, `doc.bow`, `trace.bow`.

## 4.6.0 - 21 December 2026

- `@try { ... }` with `if it fails as problem { ... }`: a line that stops with a
  mistake runs the second block instead of ending the program.
- `--background`, `--runs`, `--log` and `--stop`: a program that keeps running
  with no window.
- Commands (`^`) are the language's functions: `<` gives the value back, and a
  command can call itself.
- New examples: `try.bow`, `background.bow`, `functions.bow`.

## 4.5.2 - 21 December 2026

- The y/n question is off by default: `--ask` in the terminal, or `:ask on` in
  the shell, turns it on, and `--trust`, `@ask` and `@trust` are gone.
- One Run button in the editor.
- The package exposes `run`, `run_file`, `run_result`, `run_file_result` and
  `BowlineError`.

## 4.5.1 - 21 December 2026

- `@secret` reads a token from a file, and a secret cannot be printed, joined,
  put in a list or a map, or written to a file.
- Connectors: `telegram(key)`, `discord(key)`, `service(address, key)`. `@get`
  and `@post` take one and give back `status`, `headers`, `body` and `json`.
- `@listen` and `@answer` for a Telegram bot, over long polling.
- `@watch telegram`, `@watch file` and `@watch web`.

## 4.5.0 - 21 December 2026

- Published without separate release notes; the notes for 4.5.1 describe the
  work this version was part of.

## 4.4.2 - 21 December 2026

- Published without separate release notes.

## 4.4.1 - 21 December 2026

- New command **Bowline: Send this file to the Bowline app**, on the Bowline
  mark, the status bar and Ctrl+Alt+K.
- A small `.json` sits beside each sent file, so relative paths still mean what
  they meant.
- Setting `bowline.appFolder` says where the app is.

## 4.4.0 - 21 December 2026

- `@canvas "art.html" pieces` writes a page of moving shapes and opens it:
  `circle`, `square`, `triangle`, `ring` and `text`, with optional `spin` and
  `pulse`.
