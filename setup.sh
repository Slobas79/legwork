#!/bin/zsh
# Sets up legwork on this Mac, or checks an existing setup. Safe to run again at any time.
# Prints "ok" for each step that is done and "TODO" for what it can't do itself. Exit code 0 means ready.
cd "${0:A:h}" || exit 1

REV=3260a77d6f04ad2a5b227b1915b6a1d148140fad          # Hugging Face commit of the tested model files
MODEL=~/.lmstudio/models/unsloth/Qwen4-35B-A3B-GGUF    # legwork.py expects the files here
TESTED_ENGINE=2.87.0
# name, size in bytes, SHA-256
FILES=(
  Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf 20516282464 9ac1d6d207656af457571f7acd06896f0af1a71c40cd14ea1c99d2c1d2bd1832
  Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf 11520258240 419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4
)

todo=0
ok()   { print -r -- "ok    $*" }
note() { print -r -- "note  $*" }
fail() { print -r -- "TODO  $*"; todo=$((todo + 1)) }
sha()  { shasum -a 256 "$1" | cut -d' ' -f1 }

# Mac and Python
[[ $(uname -m) == arm64 ]] || { print "legwork needs an Apple silicon Mac."; exit 1 }
gb=$(( $(sysctl -n hw.memsize) / 1024 ** 3 ))
if (( gb >= 36 )); then ok "memory: $gb GB"
else note "memory: $gb GB. The model uses about 24 GB, and legwork is tested only with 36 GB."; fi
if python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then ok "$(python3 --version)"
else fail "Python 3.9 or newer: run xcode-select --install"; fi

# LM Studio's llama.cpp engine. legwork.py uses the newest one installed.
engines=(~/.lmstudio/extensions/backends/llama.cpp-mac-arm64-apple-metal-advsimd-*(N/))
engine=$(print -l $engines | sort -V | tail -1)
if [[ -z $engine ]]; then fail "LM Studio: install it (https://lmstudio.ai or brew install --cask lm-studio) and open it once"
elif [[ ${engine##*-} == $TESTED_ENGINE ]]; then ok "LM Studio engine ${engine##*-}"
else note "LM Studio engine ${engine##*-}. legwork is tested with $TESTED_ENGINE; the check at the end shows whether it works."; fi

# Model. A download goes to .part and is renamed only after its SHA-256 matches, so legwork never uses an unchecked file.
mkdir -p $MODEL
for name size sum in $FILES; do
  file=$MODEL/$name
  if [[ -f $file ]]; then
    print "Checking $name..."
    if [[ $(sha $file) == $sum ]]; then ok "model file $name"
    else fail "$file is not the tested version. Delete it and run ./setup.sh again."; fi
    continue
  fi
  have=$(stat -f %z $file.part 2>/dev/null || print 0)
  if (( have < size )); then
    print "Downloading $name, $(printf %.1f $(( (size - have) / 1e9 ))) GB to go. If it stops, run ./setup.sh again to resume."
    curl -fL -C - -o $file.part "https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/$REV/UD-IQ4_XS/$name" \
      || { fail "the download of $name stopped. Run ./setup.sh again to resume."; continue }
  fi
  print "Checking $name..."
  if [[ $(sha $file.part) == $sum ]]; then mv $file.part $file && ok "model file $name"
  else rm -f $file.part; fail "$name was damaged and has been deleted. Run ./setup.sh again."; fi
done

# Skill link, only for Claude Code. Other agents run legwork.py directly, see "Other agents" in README.md.
link=~/.claude/skills/legwork
if [[ ! -d ~/.claude ]]; then note "no Claude Code (~/.claude), so no skill link. For other agents, see \"Other agents\" in README.md."
elif [[ ${link:A} == ${PWD:A} ]]; then ok "skill link $link"
elif [[ -e $link || -L $link ]]; then fail "$link already exists and points to ${link:A}. Remove it, then run ./setup.sh again."
else mkdir -p ${link:h} && ln -s $PWD $link && ok "skill link $link -> $PWD"; fi

# Tests without the model
if PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -q test_legwork 2>/dev/null; then ok "offline tests"
else fail "offline tests failed. Run python3 -m unittest test_legwork to see why."; fi

if (( todo )); then print "\n$todo thing(s) to do, marked TODO above. Run ./setup.sh again afterwards."; exit 1; fi

# End-to-end: start the model, ask one small question, stop it again
if [[ $(./legwork.py status) != "running: nothing"* ]]; then
  note "a model is already running on port 1234, so the end-to-end check was skipped"
else
  print "Starting the model for one small check. It needs 25 GB of memory free and takes about a minute..."
  if out=$(./legwork.py check "Which lines download a file?" setup.sh 2>&1); then ok "end-to-end check"
  else print -r -- "$out" | tail -5; fail "the end-to-end check failed (see the lines above)"; fi
  if grep -qi security ~/.cache/legwork/server.log 2>/dev/null; then
    fail "the engine warns about security: run grep -i security ~/.cache/legwork/server.log"
  fi
  ./legwork.py stop > /dev/null
fi

if (( todo )); then print "\n$todo thing(s) to do, marked TODO above. Run ./setup.sh again afterwards."; exit 1; fi
print "\nlegwork is ready. Optional with Claude Code: show its progress in the status line, see \"Status line\" in README.md."
