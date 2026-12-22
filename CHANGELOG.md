# Changelog

Bowline is published as `bowline-language` on PyPI. 4.4.0 was the first
version published there, so this file starts at 4.4.0; the versions before it
were never published and are not listed. Dates are the PyPI upload dates, and
every line below is read from the release notes that shipped with that
version.

## 4.9.2 - 23 December 2026

- **`bowline --icon`, and the icon ships in the package.** One command gives
  every .bow file the Bowline icon and a double click that opens it in the app,
  for the account that runs it: `HKCU` only, no administrator, and
  `bowline --icon --undo` puts it back. The icon is inside the package, so the
  command works from any folder and nothing extra has to be downloaded.
- Every value is written as a list of arguments with no shell, read back out of
  the registry afterwards, and compared. A value that does not match is named
  instead of being reported as done.
- On Windows, the app says once at startup, when the icon is not set up, that
  `bowline --icon` is the one line that gives .bow files their icon.

## 4.9.1 - 23 December 2026

- **`random(n)` and `now()`.** `random(6)` gives a whole number from 0 to 5,
  from the operating system's own random source, so a die, a coin and a lucky
  answer need no library and no key. `now()` gives a map with `text`,
  `date`, `time`, `weekday` and `stamp` (milliseconds since 1970), so a program
  can read the clock and measure how long something took.
- `random` refuses a count of zero, a fraction, and anything that is not a
  number, each with the line it happened on.

## 4.9.0 - 23 December 2026

- **`split`, `join` and `trim`.** `split(text, separator)` cuts text into a list
  at every separator, `join(list, separator)` puts a list of text back together
  with the separator in between, and `trim(text)` takes the spaces, tabs and
  line endings off both ends. Together they are what a program needs to read a
  line a person typed and act on the first word of it, which is what a chat bot
  needs to answer a command.
- `split` refuses an empty separator, `join` refuses a list that holds anything
  but text, and each mistake names the line and says what to change.

## 4.8.1 - 23 December 2026

- **The Bowline app is the only thing that runs an `@laptop` line.** The
  interpreter no longer starts a command itself, not even on the machine it is
  running on: it hands each line to the app's inbox, the app runs it, and the
  answer comes back the same way. `--laptop here` is gone with it.
- If the app is closed, Bowline opens it, waits for it to say it is there, and
  then hands the lines over. The app keeps a heartbeat in its inbox, so "the app
  is open" and "the app is closed" are facts, not guesses.
- If the app is not installed, the run stops on the `@laptop` line: "@laptop
  needs the Bowline app, and the app is not beside this interpreter. Install it
  with: pip install bowline-language ..." Nothing touches the laptop.
- The app answers a laptop line even while it is busy running the program that
  asked for it, so a file with an `@laptop` block runs the same way whether it
  was started from the app or from a terminal.
- The editor's own interpreter is not the app, so it stops an `@laptop` block
  with the same sentence and offers the download instead of running the lines.
- **Only a job Bowline wrote runs.** Every job file starts with the line
  `bowline-laptop 1` and carries the app's token, one random value per install,
  kept in the inbox as `.token`. A file with no mark, no token, or another
  install's token is refused and nothing in it runs.
- **The inbox belongs to the app.** Bowline makes it readable only by its owner
  (`0700`), makes the token readable only by its owner (`0600`), and writes
  every job the app runs or refuses to `inbox/jobs.log` with its exit code and
  command. An install the account cannot write to (a package folder owned by
  another account) keeps its inbox in `~/.bowline/inbox` instead, and the app
  still opens.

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
