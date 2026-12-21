# legwork

A command-line tool that hands a coding agent's legwork to a local model. Today that is one task: `legwork.py` hands
"check many files against one rule" to Qwen4-35B-A3B, run by LM Studio's llama.cpp engine. It was called wingman until
21 December 2026. Any agent that can run shell commands can use it. `SKILL.md` is the Claude Code skill, what
Claude reads when it uses legwork. `README.md` is for people.

## Set up this Mac

Run `./setup.sh`. Do what its `TODO` lines say, then run it again until it prints `legwork is ready`.

- Ask the user before installing LM Studio, removing an existing `~/.claude/skills/legwork` link, or changing
  `~/.claude/settings.json` (the optional status line, see the README).
- The model download is 32 GB. If it stops, running `setup.sh` again resumes it.
- The last step starts the model and needs 25 GB of memory free. If it fails on memory, ask the user to close builds,
  emulators or simulators. Don't lower the limit.

## Change legwork

- One file, Python 3.9 or newer, standard library only. 3.9 is the Python that comes with macOS.
- Run `python3 -m unittest test_legwork` after every change. It needs no model and takes about a second. Add a test
  for each change in behaviour.
- After a change to how the server starts or how requests are sent, also run `./setup.sh`. It ends with one real
  check against the model.
- The accuracy in the README comes from a benchmark that isn't in this repo. After a change to the prompt, the model,
  the batch size or the sampling settings, don't claim the same accuracy without a new benchmark run.
- The model and engine are pinned in three places: `REV` and the SHA-256 values in `setup.sh`, `WEIGHTS` in
  `legwork.py`, and `TESTED_ENGINE` in `setup.sh`. Change them together.

## Keep it open for other models, tasks and agents

Legwork does one task today because that is what Qwen4 on a 36 GB Mac does well enough. Newer models may do more, and
a Mac with more memory may allow a larger context or bigger batches. Keep the door open:

- Everything that depends on the model, or on how much memory it gets, is in the model block at the top of
  `legwork.py`. Keep it there, so a new model or a larger context is a change to that block and the pins in
  `setup.sh`, not to the whole file.
- Memory limits are in GB, not percent, so they mean the same on any Mac.
- Add a task only once a model does it well enough. Give it its own prompt, answer check, tests and benchmark, and
  reuse the batching, requests and stats.
- In the docs, describe limits as what was tested ("tested with Qwen4 on a 36 GB Mac"), not as what legwork can't do.
- Any agent can use it. What `legwork.py` prints says "the agent", not Claude. What only Claude Code uses (`SKILL.md`,
  the skill link, the status line) stays optional, and `setup.sh` works without Claude Code. The README may say that
  legwork was developed and tested with Claude Code.

## Keep these as they are

The README's "Security" section explains why.

- The server listens only on 127.0.0.1 and needs the random key that each start writes to `~/.cache/legwork`, a folder
  only the owner can read. Don't add `--host 0.0.0.0`, and never print or log the key.
- Legwork ignores proxy settings, so source code never goes to a proxy.
- Model text and source lines are printed on one line without control characters, and reasons are cut to 120
  characters. A file being checked must not be able to fake legwork's output.
- This repo is meant to be public. No client or project names, paths or code, including in tests and examples.
- `SKILL.md` is loaded in other projects. Keep it short. Its `description` decides when Claude uses legwork.
