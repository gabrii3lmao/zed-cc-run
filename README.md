# Code Runner for Zed

Compiles and runs the current C or C++ file in Zed's integrated terminal.

This is a preset built on Zed's native **Tasks** (not a WASM extension). The
installer copies a small shell script and adds a global task and keyboard
shortcut.

## Requirements

- Zed
- `sh` (to run code) and `python3` (installer only)
- `cc` and `c++` in `PATH` (GCC or Clang), or set `CC`/`CXX`

## Install

```sh
./install.sh
```

The installer adds the task to `~/.config/zed/tasks.json` and the shortcut to
`~/.config/zed/keymap.json`, preserving existing settings and comments. Modified
files are backed up, and an existing shortcut is never overwritten.

Default shortcut: `ctrl-alt-n` (`cmd-alt-n` on macOS).

| Option               | Effect                                      |
| -------------------- | ------------------------------------------- |
| `--dry-run`          | Show what would change without writing      |
| `--key "ctrl-alt-r"` | Use a different shortcut                    |
| `--skip-keybinding`  | Install the task without a shortcut         |
| `--config-dir PATH`  | Use a custom Zed configuration directory    |

## Usage

1. Open a `.c` or C++ source file in Zed.
2. Press `ctrl-alt-n` (or `cmd-alt-n` on macOS).
3. Zed saves the file and opens the terminal with the compiler messages (if
   any) and the program output. Interactive programs can read from `stdin`.

Other ways to run the same task:

- Click the run icon next to `main`.
- Open the command palette and choose `task: spawn` →
  `Code Runner: Run C/C++ file`.
- Press `task: rerun` to run it again.

There are no banners: only compiler messages and program output are shown.

## Supported files and defaults

| Language | Extensions                          | Compiler |
| -------- | ----------------------------------- | -------- |
| C        | `.c`                                | `cc`     |
| C++      | `.cc`, `.cpp`, `.cxx`, `.c++`, `.C` | `c++`    |

- Default flags: `-O0 -g -Wall -Wextra`.
- Override with `CC`, `CXX`, `CFLAGS`, or `CXXFLAGS`.
- Each run compiles into a temporary directory; the binary is removed on exit.
- Standalone use: `./code-runner.sh path/to/file.c [program arguments...]`.

## Limitations

- One source file per run; no multi-file projects, CMake, or Makefiles.
- Program arguments cannot be passed through the Zed task.
- Targeted at Linux and macOS.

## Files

- `code-runner.sh` — compile and run script
- `install.py`, `install.sh` — installer
- `tasks.json`, `keymap.json` — configuration templates
- `LICENSE` — MIT license

## License

Released under the [MIT License](LICENSE).
