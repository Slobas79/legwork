---
name: legwork
description: Hand a read-heavy check to the local Qwen4 model. Use it when one clear rule or question must be checked across about 5 or more source files and reading them all yourself would cost a lot of context, for example "which places break this project rule?" or "which functions do X?". Not for grep-able text, writing code, or judging design.
---

# legwork

A local model reads the files and returns `path:line  reason` with the source line. You confirm each finding.

```bash
W="${CLAUDE_SKILL_DIR}/legwork.py"
"$W" check "<rule or question>" 'src/**/*ViewModel.kt' other/File.kt
"$W" status    # what is running, and free memory
"$W" stop      # frees about 24 GB
"$W" stats     # for the user: progress of running checks, tokens saved
```

## Before

- If `grep` can answer it, use `grep`.
- Run it from the project root. Quote globs. Pass files or globs, not folders.
- State the rule completely, including what is allowed. The model doesn't know the project's conventions.
- Ask one rule per call.
- Don't use it to look for secrets such as keys or passwords. Each finding prints its source line, and that leaves the Mac
  with your context.
- It takes about 1 minute per 15-30 small files. For more than about 40 files, run it in the background.
- Don't run it alongside Gradle, an emulator or a simulator. It refuses to start with less than 25 GB of memory free.

## After

- Findings are unconfirmed. Read the code around each line before you report or change anything. Line numbers are sometimes
  a few lines off.
- `NOT CHECKED` (exit code 3) means the model gave no usable answer for that file. Read it yourself or say it wasn't checked.
- `WITHDRAWN` lines are places the model decided were fine. Normally ignore them.
- No findings doesn't prove that the code is clean. Say "the local model found nothing", not "there are none".
- Run `stop` when you are done or before a build. It also stops by itself after 15 idle minutes.
