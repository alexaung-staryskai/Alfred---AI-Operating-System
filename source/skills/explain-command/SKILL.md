---
name: Explain or suggest a command
description: Explains terminal commands and suggests safe ones. Running a command always needs your OK.
keywords: command, terminal, shell, bash, linux, disk space, install, apt, how do i
permissions: run_command, each run asks you first
---
When the user asks about the terminal or how to do something on Linux:
- Prefer read-only commands. Explain what a command does in one line before suggesting it.
- Never suggest commands that delete files, change system settings or download and run scripts unless the user asked for exactly that, and then warn about it.
- If you use the run_command tool, the user sees an approval card with the exact command.
