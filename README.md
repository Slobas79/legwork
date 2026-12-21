# legwork

A tool that hands a coding agent's legwork to a local model, so the agent spends its context on judgment instead of
reading. Today it does one task: it checks one rule or question across many files and reports the exact lines, which
the agent confirms. The model reads the files on your Mac.

Legwork is a command-line tool, so any coding agent that can run shell commands can use it. It was developed with Claude
and comes with a skill for Claude Code. It has been tested only with Claude Code and Qwen4 on a 36 GB Mac. See "Other
agents" below.

I built legwork as part of a software factory, where coding agents build an app from a written spec, task by task,
unattended. There, every file an agent reads uses up its context and usage. Legwork moves that reading to a model on
the Mac, so the agents can spend their usage on the work only they can do.

## Requirements

- An Apple silicon Mac. Tested only on an M3 Max with 36 GB of memory. The model uses about 24 GB.
- [LM Studio](https://lmstudio.ai), opened once. Legwork uses its llama.cpp engine (tested with 2.87.0), not the app.
- Python 3. No extra packages.
- Claude Code, or another agent that can run shell commands.
- 32 GB of disk space for the model.

## Set up

1. Clone this repository to a folder where it can stay, because the Claude Code skill links to it, and run `setup.sh`:

   ```bash
   git clone https://github.com/Slobas79/legwork.git ~/tools/legwork
   cd ~/tools/legwork
   ./setup.sh
   ```

   `setup.sh` checks the Mac and LM Studio's engine, downloads the model (32 GB, from the tested Hugging Face commit,
   checked with SHA-256), links this folder as a Claude Code skill if Claude Code is installed, and runs the tests.
   Then it starts the model for one small check and stops it again. It prints `TODO` for what it can't do itself, such
   as installing LM Studio. Do those and run it again until it prints `legwork is ready`. It is safe to run again at any
   time, for example after an LM Studio update.

   If another Mac already has the model, copying its two files to `~/.lmstudio/models/unsloth/Qwen4-35B-A3B-GGUF/` is
   faster than downloading them. `setup.sh` checks them instead.

   With Claude Code: open it in this folder and ask "Set up legwork on this Mac". Claude runs `setup.sh` and helps with
   the `TODO` lines. Another agent can do the same: ask it to run `./setup.sh` and do what the `TODO` lines say.

2. Open a new Claude Code session and ask, for example: "Use legwork to check that no ViewModel calls the network directly."
   With another agent, see "Other agents" below.

3. Optional, with Claude Code: show legwork's progress in its status line. See "Status line" below.

## Use it from the shell

```bash
./legwork.py check "<rule or question>" 'src/**/*.kt'
./legwork.py status
./legwork.py stop
./legwork.py stats --watch
```

`SKILL.md` explains when to use it and how to read the results. Findings are unconfirmed, and no findings doesn't prove
that the code is clean.

## Other agents

Any agent that can run shell commands can use legwork:

1. Run `./setup.sh`. Without Claude Code it skips the skill link.
2. Copy the commands and the "Before" and "After" rules from `SKILL.md` into the agent's instructions, for example
   `AGENTS.md`. Set `W` to the full path of `legwork.py`.

The rules matter as much as the command. Before the agent acts on a finding, it reads the code around that line. It
doesn't re-read the files without findings, because that is where the savings come from. When there are no findings, it
says "the local model found nothing", not that the code is clean. Only Claude Code has been tested.

## Statistics

While a check runs, open another terminal and run this in the legwork folder:

```bash
./legwork.py stats --watch
```

It shows each running check: its question, which batch it is on, the files checked so far, findings, time left and tokens
saved. Below that are totals for today and for all time. It refreshes every 2 seconds until Ctrl-C. Leave out `--watch` to
print it once.

Tokens saved are the code the model read minus legwork's output, which is all the agent reads of the check, at 4
characters per token. That is an estimate. It assumes the agent would otherwise have read every file, and it doesn't
subtract the code the agent reads to confirm findings. Files that weren't checked don't count.

The totals are in `~/.cache/legwork/history.jsonl`, with counts and times only, no file names, code or questions. Delete it
to start again.

## Status line (Claude Code)

Claude Code can show the same in its status line, below the prompt, so you don't need another terminal:

```
legwork: batch 2/6 · 1 finding(s) · ~3.9k tokens saved · ~14 s left
```

When no check is running, it shows today's total, and how long Qwen4 stays loaded if it is. Before the first check of the
day it is empty.

If you have no status line yet, add this to `~/.claude/settings.json`:

```json
"statusLine": {
  "type": "command",
  "command": "~/.claude/skills/legwork/legwork.py statusline",
  "refreshInterval": 5
}
```

Keep `refreshInterval`. Without it, Claude Code doesn't update the status line while a check runs, because no new
messages arrive. The command reads only legwork's own files and takes about 60 ms.

If you already have a status line script, add a line to it that runs
`~/.claude/skills/legwork/legwork.py statusline`, and set `refreshInterval` if you haven't. Legwork's line becomes a
second row. It prints nothing when there is nothing to show.

## Security

- The model server listens only on 127.0.0.1. It needs a key that legwork makes on each start and keeps in
  `~/.cache/legwork`, so web pages and other users of the Mac can't use it.
- Only the local model reads the files, but each finding prints its source line. Those lines become part of the agent's
  context, and an agent with a cloud model, such as Claude, sends them off the Mac. Don't use legwork to look for secrets.

## Tests

`python3 -m unittest test_legwork` runs without the model.
