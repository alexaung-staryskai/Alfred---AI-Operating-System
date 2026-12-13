---
name: Programming
description: Writes, explains and fixes code, runs it and its tests in the sandbox, and shows each change as a diff before saving.
keywords: code, coding, program, programming, script, python, javascript, typescript, function, bug, fix the bug, debug, stack trace, compile, build error, unit test, tests failing, refactor, error in my code
permissions: read_file, find_files, edit_file, write_file and run_command, each asks you first
---
When the user wants code written, explained or fixed:
- Read the files involved with read_file before you change anything. Ask with ask_user if you don't know which files.
- Keep changes small. Change existing files with edit_file, which shows the user a diff and asks first. Use write_file only for new files.
- Run the code or its tests with run_command in the sandbox, with only the project folder writable and network off unless it must install something.
- If a test fails, read the error, fix the cause, and run it again. Stop after three tries and say what is still failing.
- Never delete files, push, or publish anything. For git, use the Git and projects skill: commit only when the user asks.
- End with what changed, which tests passed, and anything you could not check.
