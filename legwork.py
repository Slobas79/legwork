#!/usr/bin/env python3
"""Lets an agent such as Claude Code hand "read many files, find the places that match" work to a local model.

  legwork.py check "<rule or question>" <file or quoted glob>...
  legwork.py start | stop | status
  legwork.py stats [--watch] | statusline

`check` starts the model if none is running. Only the local model reads the files. The agent sees the lines it reports.
Exit codes for `check`: 0 = every file was checked, 3 = some files were not checked, 1 or 2 = could not run.
`stats` is for you, in another terminal: the progress of running checks, and how many tokens they saved the agent.
`statusline` prints the same in one line, for Claude Code's status line (see README.md).
"""
import argparse, glob, json, os, pathlib, re, secrets, signal, subprocess, sys, time, urllib.error, urllib.request

URL = "http://127.0.0.1:1234"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # a proxy setting must not receive the source code
LMSTUDIO = pathlib.Path.home() / ".lmstudio"
STATE = pathlib.Path.home() / ".cache/legwork"
PID, LOG, USED, KEY = STATE / "pid", STATE / "server.log", STATE / "last-used", STATE / "api-key"
HISTORY = STATE / "history.jsonl"   # one line of counts per finished check; running checks write STATE / run-<pid>.json

# The model. Everything that depends on it or on how much memory it gets is here, so a newer model, or a larger
# context on a Mac with more memory, is a change to this block and to the pins in setup.sh. Then run a new benchmark.
MODEL_NAME, MODEL_ID = "Qwen4", "qwen4-35b-a3b"
WEIGHTS = LMSTUDIO / "models/unsloth/Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf"
CONTEXT_TOKENS = 48000
MEMORY_GB = 24              # the most the server may use
MIN_FREE_GB_TO_START = 25   # 70% of the 36 GB Mac it was tested on
BATCH_TOKENS = 7000         # size used in the benchmark
MAX_FILE_TOKENS = 24000     # a larger file plus the answer would not fit the context
MAX_ANSWER_TOKENS = 14000
SAMPLING = {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "min_p": 0}   # the model's recommended settings
QWEN36 = "qwen3.6-35b-a3b"  # used instead when it is loaded by hand in LM Studio

ATTEMPTS = 3
IDLE_SECONDS = 15 * 60
MIN_FREE_GB_TO_RUN, MAX_SWAP_GROWTH_MB = 4, 3072   # 4 GB is 12% of the 36 GB Mac it was tested on

SYSTEM = (
    "You check source files for one specific question. Lines are numbered. Answer with a JSON array only, "
    'no prose: [{"file": "<path as given>", "line": <number>, "reason": "<max 15 words>", "match": <true or false>}]. '
    "Report each match once, at the line that is most directly responsible. Report only real matches. If you notice "
    'while writing the reason that a place is fine after all, set "match" to false. If there are none, answer [].'
)


# --- model ---------------------------------------------------------------------------------------------------------

def key_header():
    """The key of our server, which keeps web pages and other users out of it. LM Studio doesn't get it."""
    return {"Authorization": "Bearer " + KEY.read_text().strip()} if KEY.exists() else {}


def get(path, timeout=3, ours=True):
    try:
        request = urllib.request.Request(URL + path, headers=key_header() if ours else {})
        with OPENER.open(request, timeout=timeout) as resp:
            return json.load(resp)
    except (OSError, ValueError):
        return None


def running_model():
    """The id of a usable model on port 1234: our server, or Qwen3.6 loaded by hand in LM Studio."""
    if (get("/health") or {}).get("status") == "ok":
        ids = [m["id"] for m in (get("/v1/models") or {}).get("data", [])]
        return MODEL_ID if MODEL_ID in ids else None
    loaded = [m["id"] for m in (get("/api/v0/models", ours=False) or {}).get("data", []) if m.get("state") == "loaded"]
    return QWEN36 if QWEN36 in loaded else None


def free_gb():
    """Free memory in GB, not percent, so the limits mean the same on a Mac with more memory."""
    out = subprocess.run(["memory_pressure", "-Q"], capture_output=True, text=True).stdout
    percent = int(re.search(r"percentage: (\d+)%", out).group(1))
    total = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout)
    return total / 1024 ** 3 * percent / 100


def swap_mb():
    out = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True).stdout
    return float(re.search(r"used = ([\d.]+)M", out).group(1))


def server_pid():
    """The pid of our background process, or None. Checks the command, because macOS reuses pids."""
    if not PID.exists():
        return None
    pid = PID.read_text().strip()
    command = subprocess.run(["ps", "-o", "command=", "-p", pid], capture_output=True, text=True).stdout
    return int(pid) if "legwork.py _serve" in command else None


def start():
    model = running_model()
    if model:
        return model
    if subprocess.run(["lsof", "-nP", "-t", "-iTCP:1234", "-sTCP:LISTEN"], capture_output=True).stdout:
        sys.exit("legwork: port 1234 is in use. If it is LM Studio, run `lms server stop` first.")
    free = free_gb()
    if free < MIN_FREE_GB_TO_START:
        sys.exit(f"legwork: only {free:.1f} GB of memory is free and {MODEL_NAME} needs {MIN_FREE_GB_TO_START} GB. "
                 "Close Gradle, emulators or other large apps first.")
    STATE.mkdir(parents=True, exist_ok=True)
    STATE.chmod(0o700)
    KEY.write_text(secrets.token_hex(32))
    USED.touch()
    with open(LOG, "w") as log:
        process = subprocess.Popen([sys.executable, os.path.abspath(__file__), "_serve"], stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=log, start_new_session=True)
    PID.write_text(str(process.pid))
    for _ in range(120):
        if process.poll() is not None:
            break
        if running_model():
            return MODEL_ID
        time.sleep(1)
    stop()
    sys.exit(f"legwork: {MODEL_NAME} did not start. Last lines of the log:\n" + "\n".join(LOG.read_text().splitlines()[-8:]))


def stop():
    pid = server_pid()
    if pid:
        os.kill(pid, signal.SIGTERM)
        for _ in range(30):
            if not server_pid():
                break
            time.sleep(0.5)
    PID.unlink(missing_ok=True)
    return bool(pid)


def serve():
    """Runs in the background: the model server, a memory watchdog and the idle timer."""
    engines = (LMSTUDIO / "extensions/backends").glob("llama.cpp-mac-arm64-apple-metal-advsimd-*")
    engine = max(engines, key=lambda p: [int(n) for n in p.name.rsplit("-", 1)[1].split(".")])
    server = subprocess.Popen([
        "./llama-server", "-m", str(WEIGHTS), "--alias", MODEL_ID, "--host", "127.0.0.1", "--port", "1234",
        "-c", str(CONTEXT_TOKENS), "-np", "1", "--load-mode", "mmap", "--lazy-mode", "on", "--fit", "on",
        "--fit-unified-limit", str(MEMORY_GB * 1024), "--cache-ram", "0", "--no-mmproj", "--min-p", "0", "--jinja",
        "--api-key-file", str(KEY), "--no-slots", "--no-webui", "--cors-origins", "localhost"], cwd=engine)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    swap_at_start = swap_mb()
    try:
        while server.poll() is None:
            free, swap = free_gb(), swap_mb() - swap_at_start
            if free < MIN_FREE_GB_TO_RUN or swap > MAX_SWAP_GROWTH_MB:
                print(f"legwork: stopped because memory ran low ({free:.1f} GB free, swap +{swap:.0f} MB)", flush=True)
                break
            if time.time() - USED.stat().st_mtime > IDLE_SECONDS:
                print("legwork: stopped after being idle", flush=True)
                break
            time.sleep(2)
    finally:
        server.terminate()
        try:
            server.wait(10)
        except subprocess.TimeoutExpired:
            server.kill()


def ask(model, user):
    """Returns (answer, None) or (None, problem)."""
    body = {"model": model, "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
            "max_tokens": MAX_ANSWER_TOKENS} | SAMPLING
    headers = {"Content-Type": "application/json"} | (key_header() if model == MODEL_ID else {})
    request = urllib.request.Request(URL + "/v1/chat/completions", json.dumps(body).encode(), headers)
    if STATE.exists():
        USED.touch()
    try:
        with OPENER.open(request, timeout=IDLE_SECONDS - 60) as resp:
            choice = json.load(resp)["choices"][0]
    except urllib.error.HTTPError as e:
        return None, f"server error {e.code}: {e.read().decode(errors='replace')[:200]}"
    except (OSError, ValueError, KeyError) as e:
        return None, f"no answer from the model: {e}"
    if choice["finish_reason"] != "stop":
        return None, f"answer was cut off ({choice['finish_reason']})"
    return choice["message"].get("content") or "", None


# --- check ---------------------------------------------------------------------------------------------------------

def find_files(patterns):
    files = []
    for pattern in patterns:
        found = [pattern] if os.path.isfile(pattern) else sorted(f for f in glob.glob(pattern, recursive=True) if os.path.isfile(f))
        if not found:
            sys.exit(f"legwork: no files match {pattern!r}. For a folder, use a quoted glob such as 'src/**/*.kt'.")
        files += found
    return list(dict.fromkeys(files))


def numbered(path, text):
    return f"=== FILE {path}\n" + "\n".join(f"{i}: {line}" for i, line in enumerate(text.splitlines(), 1)) + "\n"


def tokens(path, text):
    return len(numbered(path, text)) // 4


def make_batches(files):
    batches, size = [], BATCH_TOKENS
    for path, text in files.items():
        count = tokens(path, text)
        if size + count > BATCH_TOKENS:
            batches.append({})
            size = 0
        batches[-1][path] = text
        size += count
    return batches


def one_line(text, limit):
    """Text from the model or a file, shortened to one line, so it can't pass for legwork's own output."""
    return re.sub(r"[\s\x00-\x1f\x7f-\x9f]+", " ", str(text)).strip()[:limit]


def parse(answer):
    """The list of reports, or None if the answer is not the JSON we asked for."""
    match = re.search(r"\[.*\]", answer, flags=re.S)
    try:
        items = json.loads(match.group(0)) if match else None
        return [(str(i["file"]), int(i["line"]), one_line(i.get("reason", ""), 120), i.get("match") is not False) for i in items]
    except (ValueError, TypeError, KeyError):
        return None


def check_batch(model, question, batch):
    """Returns (findings, rejected, problem). Findings point at a file in the batch and at a line that exists."""
    prompt = "".join(numbered(p, t) for p, t in batch.items()) + "\nQUESTION:\n" + question
    for _ in range(ATTEMPTS):
        answer, problem = ask(model, prompt)
        items = parse(answer) if answer is not None else None
        if items is None:
            problem = problem or "answer was not valid JSON"
            continue
        findings, rejected = [], []
        for path, line, reason, match in items:
            lines = batch[path].splitlines() if path in batch else []
            if not match:
                rejected.append(f"WITHDRAWN by the model: {one_line(path, 200)}:{line}  {reason}")
            elif 1 <= line <= len(lines):
                findings.append((path, line, reason, one_line(lines[line - 1], 200)))
            else:
                rejected.append(f"DROPPED (no such file or line): {one_line(path, 200)}:{line}  {reason}")
        return list(dict.fromkeys(findings)), rejected, None
    return [], [], problem


def check(question, patterns):
    started, files, skipped = time.time(), {}, {}
    for path in find_files(patterns):
        try:
            text = pathlib.Path(path).read_text()
        except UnicodeDecodeError:
            skipped[path] = "not a text file"
            continue
        if tokens(path, text) > MAX_FILE_TOKENS:
            skipped[path] = "too large"
        else:
            files[path] = text
    batches = make_batches(files)
    STATE.mkdir(parents=True, exist_ok=True)  # start() doesn't make it when LM Studio runs the model
    STATE.chmod(0o700)
    progress = STATE / f"run-{os.getpid()}.json"
    run = {"pid": os.getpid(), "question": one_line(question, 100), "model": "starting", "started": started,
           "batches": len(batches), "batches_done": 0, "files": len(files) + len(skipped), "checked": 0,
           "not_checked": len(skipped), "findings": 0, "read": 0, "shown": 0}   # read and shown are characters

    def show(text, stream=sys.stdout):
        """Prints for the agent and counts the characters, for `stats`."""
        print(text, file=stream, flush=True)
        run["shown"] += len(text) + 1

    try:
        save(progress, run)
        model = run["model"] = start() if batches else "no model"
        run["updated"] = run["checking_since"] = time.time()
        save(progress, run)
        total, rejected_total = 0, []
        for number, batch in enumerate(batches, 1):
            show(f"[{number}/{len(batches)}] {len(batch)} file(s)", sys.stderr)
            findings, rejected, problem = check_batch(model, question, batch)
            for path, line, reason, source in findings:
                show(f"{path}:{line}  {reason}\n    {source}")
            total += len(findings)
            rejected_total += rejected
            if problem:
                skipped.update(dict.fromkeys(batch, problem))
            else:
                run["checked"] += len(batch)
                run["read"] += sum(len(numbered(p, t)) for p, t in batch.items())
            run.update(batches_done=number, not_checked=len(skipped), findings=total, updated=time.time())
            save(progress, run)
        for item in rejected_total:
            show(item)
        for path, why in skipped.items():
            show(f"NOT CHECKED: {path} ({why})")
        count = len(files) + sum(p not in files for p in skipped)
        show(f"{total} finding(s), unconfirmed. Checked {count - len(skipped)} of {count} files in {time.time() - started:.0f} s with {model}.")
        return 3 if skipped else 0
    finally:
        progress.unlink(missing_ok=True)
        if run["batches_done"]:
            with open(HISTORY, "a") as history:
                history.write(json.dumps({key: run[key] for key in ("model", "checked", "findings", "read", "shown")}
                                         | {"ended": time.time(), "seconds": round(time.time() - started)}) + "\n")


def save(path, data):
    """Replaces the file in one step, so `stats` never reads half of it."""
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data))
    os.replace(temporary, path)


# --- stats ---------------------------------------------------------------------------------------------------------

def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def duration(seconds):
    return f"{seconds / 60:.0f} min" if seconds >= 90 else f"{max(seconds, 0):.0f} s"


def saved(read, shown):
    """Read and shown are characters. The agent would have read the files. It read legwork's output instead."""
    return f"about {(read - shown) // 4:,} tokens saved ({read // 4:,} read by the model, {shown // 4:,} shown to the agent)"


def short(tokens):
    """23,343 as 23k, for the status line."""
    return str(tokens) if abs(tokens) < 1000 else f"{tokens / 1000:.{1 if abs(tokens) < 10000 else 0}f}k"


def running_checks():
    """The progress of each check that is running. Removes the files of checks that stopped without cleaning up."""
    runs = []
    for path in sorted(STATE.glob("run-*.json")):
        try:
            run = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if alive(run["pid"]):
            runs.append(run)
        else:
            path.unlink(missing_ok=True)
    return runs


def time_left(run, now):
    done = run["batches_done"]
    if done:
        return (run["updated"] - run["checking_since"]) / done * (run["batches"] - done) - (now - run["updated"])


def finished_checks():
    """All finished checks, and today's."""
    history = [json.loads(line) for line in HISTORY.read_text().splitlines()] if HISTORY.exists() else []
    return history, [h for h in history if time.strftime("%Y-%m-%d", time.localtime(h["ended"])) == time.strftime("%Y-%m-%d")]


def stats():
    now, lines = time.time(), []
    for run in running_checks():
        done, batches, left = run["batches_done"], run["batches"], time_left(run, now)
        lines.append(f'Running: "{run["question"]}" with {run["model"]}')
        lines.append(f"  batch {min(done + 1, batches)} of {batches}, {run['checked']} of {run['files']} files checked, "
                     f"{run['not_checked']} not checked, {run['findings']} finding(s)")
        lines.append(f"  {duration(now - run['started'])} so far" + (f", about {duration(left)} left" if done else ""))
        lines.append(f"  {saved(run['read'], run['shown'])} so far")
    idle = not lines
    if idle:
        lines.append("Running: no check")
    model = running_model()
    model_line = f"Model: {model or 'not running'}, memory free {free_gb():.1f} GB"
    if model == MODEL_ID and idle and USED.exists():
        model_line += f", stops by itself in {duration(IDLE_SECONDS - (now - USED.stat().st_mtime))} if not used"
    lines.append(model_line)
    history, today = finished_checks()
    for label, group in ("Today", today), ("All time", history):
        if not group:
            lines.append(f"{label}: no checks")
            continue
        total ={key: sum(h[key] for h in group) for key in ("checked", "findings", "seconds", "read", "shown")}
        lines.append(f"{label}: {len(group)} check(s), {total['checked']} files, {total['findings']} finding(s), "
                     f"{duration(total['seconds'])}, {saved(total['read'], total['shown'])}")
    lines.append("Tokens are estimated at 4 characters each. The agent's reading to confirm findings is not subtracted.")
    return "\n".join(lines)


def statusline():
    """One line for Claude Code's status line, or "". Reads only legwork's files, because it runs every few seconds."""
    now, parts = time.time(), []
    for run in running_checks():
        done, batches, left = run["batches_done"], run["batches"], time_left(run, now)
        parts.append(f"batch {min(done + 1, batches)}/{batches} · {run['findings']} finding(s) · "
                     f"~{short((run['read'] - run['shown']) // 4)} tokens saved" + (f" · ~{duration(left)} left" if done else ""))
    if not parts:
        if server_pid() and USED.exists():
            parts.append(f"{MODEL_NAME} loaded, stops in {duration(IDLE_SECONDS - (now - USED.stat().st_mtime))}")
        _, today = finished_checks()
        if today:
            parts.append(f"today {len(today)} check(s), ~{short(sum(h['read'] - h['shown'] for h in today) // 4)} tokens saved")
    return "legwork: " + " | ".join(parts) if parts else ""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True, metavar="check|start|stop|status|stats|statusline")
    c = commands.add_parser("check")
    c.add_argument("question")
    c.add_argument("files", nargs="+")
    commands.add_parser("stats").add_argument("--watch", action="store_true", help="refresh every 2 seconds until Ctrl-C")
    for name in ("start", "stop", "status", "statusline", "_serve"):
        commands.add_parser(name)
    args = parser.parse_args()
    if args.command == "check":
        sys.exit(check(args.question, args.files))
    elif args.command == "stats":
        try:
            while True:
                print(("\x1b[H\x1b[2J" if args.watch else "") + stats(), flush=True)  # clears the screen
                if not args.watch:
                    break
                time.sleep(2)
        except KeyboardInterrupt:
            pass
    elif args.command == "statusline":
        line = statusline()  # doesn't read stdin, so it also works when run by hand
        if line:
            print(line)  # nothing at all otherwise, so it doesn't add an empty row to another status line
    elif args.command == "start":
        print(f"running: {start()}")
    elif args.command == "stop":
        print("stopped" if stop() else f"{MODEL_NAME} was not running")
    elif args.command == "status":
        print(f"running: {running_model() or 'nothing'}, memory free: {free_gb():.1f} GB")
    else:
        serve()


if __name__ == "__main__":
    main()
