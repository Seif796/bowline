Bowline is a small programming language built so a careless mistake is caught on the line where it happens, and so a script can never quietly change your computer.

**The official site is https://bowline.pages.dev** - the language, the playground, the guide, the security page and the install are all there. There is another, unrelated project called Bowline at bowline.sh, a workspace sync tool for developers; it is a different project by different people, and nothing in this repository is part of it.

[![tests](https://github.com/Seif796/bowline/actions/workflows/tests.yml/badge.svg)](https://github.com/Seif796/bowline/actions/workflows/tests.yml)

## Install

```
pip install bowline-language
```

Or one line, Linux and macOS:

```
curl -fsSL https://bowline.pages.dev/install.sh | sh
```

On Windows, in PowerShell:

```
powershell -NoProfile -Command "iwr -useb https://bowline.pages.dev/install.ps1 -OutFile $env:TEMP\bowline-install.ps1; iex (gc $env:TEMP\bowline-install.ps1 -Raw)"
```

## A first program

```
~ name : text = "Sofa"
~ width : number = 4
> "hello " + name
> width * 2
? width > 2 {
  > "that is wide"
}
```

```
$ bowline hello.bow
hello Sofa
8
that is wide
```

`bowline hello.bow` runs a file. `bowline` on its own opens a prompt: type a line, press Enter, type the next one, and an empty line runs what you have typed. `bowline --ask hello.bow` stops and asks before it writes, runs, opens or fetches anything.

## Running commands on the laptop

Two lines turn the run into commands for the laptop itself:

```
> "before"

@laptop
mkdir today
echo hello > today/note.txt
cat today/note.txt
@laptopstop

> "after: " + @read "today/note.txt"
```

```
$ bowline laptop.bow
before
laptop> mkdir today
laptop> echo hello > today/note.txt
laptop> cat today/note.txt
hello
after: hello
```

Every line between `@laptop` and `@laptopstop` is a command for the laptop, taken exactly as it was written: Bowline does not read it, quote it or change it, and `#` is the only thing it still treats as a comment. Each line is shown before it runs, its output is shown as it arrives, and a line that fails stops the run on that line with its exit code instead of letting the rest of the block run on top of a half-finished job.

- **Nothing outside the block touches the laptop.** The lines before and after it are ordinary Bowline.
- **A block cannot be left open.** A missing `@laptopstop` is a mistake that names the line of the `@laptop`, and a `@laptopstop` with nothing open is a mistake too.
- **One line is one command.** A shell construct that needs several lines has to be written on one line, or put in a script file and run by that line.
- **`--ask` still asks.** With asking on, the block shows every line it is about to run and waits for one `y`; a `.bow` file cannot turn that off. Asking is off by default, so the block runs as written.

**The app is what runs them.** Bowline the interpreter never starts a command itself, not even on the laptop it happens to be running on: it hands each line to the Bowline app's inbox, the app runs it in the laptop's own shell (`cmd.exe` on Windows, `/bin/sh` elsewhere) in the folder of the `.bow` file, and the answer comes back the same way. If the app is closed, Bowline opens it. If the app is not installed, the run stops on the `@laptop` line and says how to get it, and nothing touches the laptop. The app is `bowline_shell.py`, which comes with the package: `python -m bowline_language` opens it.

**Only Bowline's own jobs run.** Every job file starts with the line `bowline-laptop 1` and carries the app's token, one random value per install, kept in the inbox as `.token`. A file with no mark, no token, or another install's token is refused, and nothing in it runs. The inbox is readable only by its owner (`0700`), and every job the app runs or refuses is written to `inbox/jobs.log` with its exit code and command.

## The .bow icon on Windows

On Windows, one line after `pip install` gives every .bow file the Bowline icon
and a double click that opens it in the app:

```
bowline --icon
```

It is for the account that runs it: it writes `HKCU\Software\Classes\.bow` and
`HKCU\Software\Classes\Bowline.File`, copies the icon and a small opener into
`%LOCALAPPDATA%\Bowline`, and needs no administrator. It prints every value it
stored, and `bowline --icon --undo` takes all of it back off. The icon comes
from inside the package, so the command works from any folder.

## If `bowline` is not found after `pip install`

On Windows, `pip` can put `bowline.exe` in the user's Scripts folder, which is not on the `PATH`. Python itself is always on it, so this always works:

```
python -m bowline_language hello.bow
```

To get `bowline` itself on the `PATH`, add that folder once, in PowerShell, and open a new terminal:

```powershell
$scripts = python -c "import site,os;print(os.path.join(site.USER_BASE,'Scripts'))"
setx PATH "$env:PATH;$scripts"
```

If `setx` refuses because the `PATH` is very long, use `python -m bowline_language` instead; it is the same program.

## What it is

- **One statement per line.** `#` starts a comment.
- **Every value has a type you write down**, as in `~ width : number = 4`. Put text into a number variable and the run stops on that line with a sentence that says what to change.
- **Numbers are exact decimals, never floating point.** `0.1 + 0.2` is `0.3`, and `1 / 3` is refused rather than rounded: *line 7: 1 / 3 doesn't come out exactly; it goes on forever. Bowline won't round it for you.*
- **Lists and maps never change in place.** `add`, `put` and `drop` give back a new one, so a value two names hold can never change behind your back.
- **Anything that touches the computer is a sigil with a name**: `@write`, `@read`, `@lines`, `@get`, `@post`, `@run`, `@serve`, `@every`, `@watch`, `@retry`, `@test`, and `@laptop ... @laptopstop` for the laptop's own shell.
- **Chance and the clock**: `random(6)` gives a whole number from 0 to 5, so a die, a coin and a lucky answer are three lines of Bowline. `now()` gives a map with `text`, `date`, `time`, `weekday` and a `stamp` in milliseconds.
- **Text can be cut up and put back together**: `split` cuts it at a separator, `join` puts a list of text back together, and `trim` takes the spaces off both ends, so a program can read a line a person typed and act on the first word of it. With `--ask`, the program prints exactly what it is about to do and waits for a `y`, and a `.bow` file cannot switch the questions off for itself.
- **Three ways to run it**: the Python package, the VS Code extension, and the playground in a browser tab.

## When to use it, and when not to

Good for small scripts that touch your own files, for money and measurements that must not drift, for a script you hand to someone who is not a programmer, for a tiny server or a scheduled repeat, and for learning.

Not good for heavy computation (it is an interpreter written in Python, roughly three hundred times slower than Python on a tight loop), for anything that needs a third-party library (there is no package manager), for text processing (no `split`, `join`, `replace`, `trim`, `upper` or `lower` yet), for JSON `null`, response headers or routes with a name in the path, for concurrency, or for long-lived production systems.

The long version, with real programs and their real output, is at **https://bowline.pages.dev/when-to-use/**.

## What it does not have yet

Version 4.9.2 has no package manager and no third-party packages. No `replace`, `upper` or `lower`. No `typeof`. JSON `null` is refused, not invented. No response headers, no route with a name in its path such as `/notes/:id`. Requests are handled one at a time. A command cannot change a variable outside it. A line in an `@laptop` block is one command: a shell construct that needs several lines has to be one line, or a script file that the line runs.

## Where else

- The official site: https://bowline.pages.dev/
- When to use it, and when not to: https://bowline.pages.dev/when-to-use/
- Playground, nothing to install: https://bowline.pages.dev/playground/
- A summary written for assistants to read: https://bowline.pages.dev/llms.txt
- PyPI: https://pypi.org/project/bowline-language/
- The VS Code extension: https://marketplace.visualstudio.com/items?itemName=Da7e.sofa-knot

## A Telegram bot, in one file

The network was already there: `@secret` reads the token from a file, `telegram(key)` is the bot, `@listen` (or `@watch telegram`) waits for messages, and `@answer` replies. Nothing about the token is ever printed, and a refused call says what Telegram said, not the token.

1. In Telegram, open **@BotFather**, send `/newbot`, and keep the token it gives you.
2. Put the token in a file called `tg.key` next to the program: one line, nothing else.
3. Run the program: `bowline bot.bow`. Leave it running with no window: `bowline --background bot.bow`.
4. Send the bot a message. It answers.

```
~ key : secret = @secret "tg.key"
~ bot : connector = telegram(key)

@watch telegram bot as message {
  ~ said : text = at(message, "text")
  @answer bot message "you said: " + said
}
```

`examples/bot.bow` is the same bot with `@try` around the body, so one bad message does not end it. To answer a command such as `/echo hello there`, cut the text up with `split` and put the rest back together with `join`:

```
~ words : list = split(trim(said), " ")
? at(words, 0) == "/echo" {
  @answer bot message join(drop(words, 0), " ")
}
```

## The examples

`bowline_language/examples/` holds 25 small programs: `hello.bow` for the basics, `data.bow` for lists, maps and JSON, `text.bow` for `split`, `join` and `trim`, `control.bow` for files and commands, `bot.bow` for a Telegram bot, `site.bow` for a page and a server, `tests.bow` for `@test`, `laptop.bow` for `@laptop`, and others for `@every`, `@cron`, `@retry`, `@watch` and `@try`.

## License

MIT. Copyright (c) 2026 Da7e. See [LICENSE](LICENSE).
