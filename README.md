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

## What it is

- **One statement per line.** `#` starts a comment.
- **Every value has a type you write down**, as in `~ width : number = 4`. Put text into a number variable and the run stops on that line with a sentence that says what to change.
- **Numbers are exact decimals, never floating point.** `0.1 + 0.2` is `0.3`, and `1 / 3` is refused rather than rounded: *line 7: 1 / 3 doesn't come out exactly; it goes on forever. Bowline won't round it for you.*
- **Lists and maps never change in place.** `add`, `put` and `drop` give back a new one, so a value two names hold can never change behind your back.
- **Anything that touches the computer is a sigil with a name**: `@write`, `@read`, `@lines`, `@get`, `@post`, `@run`, `@serve`, `@every`, `@watch`, `@retry`, `@test`. With `--ask`, the program prints exactly what it is about to do and waits for a `y`, and a `.bow` file cannot switch the questions off for itself.
- **Three ways to run it**: the Python package, the VS Code extension, and the playground in a browser tab.

## When to use it, and when not to

Good for small scripts that touch your own files, for money and measurements that must not drift, for a script you hand to someone who is not a programmer, for a tiny server or a scheduled repeat, and for learning.

Not good for heavy computation (it is an interpreter written in Python, roughly three hundred times slower than Python on a tight loop), for anything that needs a third-party library (there is no package manager), for text processing (no `split`, `join`, `replace`, `trim`, `upper` or `lower` yet), for JSON `null`, response headers or routes with a name in the path, for concurrency, or for long-lived production systems.

The long version, with real programs and their real output, is at **https://bowline.pages.dev/when-to-use/**.

## What it does not have yet

Version 4.7.3 has no package manager and no third-party packages. No `split`, `join`, `replace`, `trim`, `upper` or `lower`. No `typeof`. JSON `null` is refused, not invented. No response headers, no route with a name in its path such as `/notes/:id`. Requests are handled one at a time. A command cannot change a variable outside it.

## Where else

- The official site: https://bowline.pages.dev/
- When to use it, and when not to: https://bowline.pages.dev/when-to-use/
- Playground, nothing to install: https://bowline.pages.dev/playground/
- A summary written for assistants to read: https://bowline.pages.dev/llms.txt
- PyPI: https://pypi.org/project/bowline-language/
- The VS Code extension: https://marketplace.visualstudio.com/items?itemName=Da7e.sofa-knot

## The examples

`bowline_language/examples/` holds 23 small programs: `hello.bow` for the basics, `data.bow` for lists, maps and JSON, `control.bow` for files and commands, `site.bow` for a page and a server, `tests.bow` for `@test`, and others for `@every`, `@cron`, `@retry`, `@watch` and `@try`.

## License

MIT. Copyright (c) 2026 Da7e. See [LICENSE](LICENSE).
