"""Svareon v0.8.2: how the AI engine (llama.cpp's llama-server) is started, so it reads more in the same memory.

A3  Bigger working memory at about the same cost. The context is 16,384 word-pieces (v0.8.1: 8,192) and the engine's
    working memory (the KV cache) is kept compressed (q8_0, which needs flash attention). A q8_0 entry is about half the
    size of v0.8.1's f16 one, so twice the context takes about the same memory. Computers with less than 7 GiB of
    measured memory (below Svareon's 8 GB floor) keep 8,192. "How much it reads" in Settings › On-device AI stays the
    person's choice: a value they picked there is used as it is. It is human-only: the AI has no tool that changes a
    setting, and the prompt guard refuses and logs an ask to change it (guard.py, protect.py).

A4  The start of the prompt is reused between turns. Tasks talk to slot 0 of the engine and short side calls (sorting an
    ask, the "did I answer it?" check, summaries, the terminal helper) to slot 1, so a side call no longer throws away the
    task's cached prompt (bug #94). Both slots share one memory pool: the task's context plus SIDE_CTX for side calls,
    with the task capped at its context. llama-server queues a call for a busy slot itself, so side calls wait their
    turn on their own slot. Context checkpoints (copies of the model's running state that let a prompt be reused) and
    the engine's own prompt store in memory are bounded, so reuse does not grow the engine's memory on an 8 GB computer.

A13 No helper draft model on computers under 12 GB of memory (#83): the draft model's ~0.7 GB is better left to the rest
    of the system there. On bigger computers the first-start speed check (speedcheck.py) keeps it only if it makes
    answers at least DRAFT_MIN_GAIN times faster.

    The system text and the earlier turns stay the same from turn to turn: what changes each turn (the right-now note
    with its time, the kind, the plan) goes after the newest message's own words (turn_part), so a follow-up re-reads
    only the last answer and the new message.

Hooks for other parts: context_size() is the one place that says how many word-pieces a task may use (the context
budget reads it through Runtime.ctx()); slot ids go in the request body as "id_slot".

Licensed under the Apache License, Version 2.0.
"""
GIB = 1024 ** 3

CTX_DEFAULT = 16384           # word-pieces a task may use (A3)
CTX_SMALL = 8192              # below SMALL_RAM
SMALL_RAM = 7.0 * GIB         # an 8 GB computer reports about 7.6-7.8 GiB; less than this is below Svareon's floor
SIDE_CTX = 2048               # extra room in the shared pool for side calls (slot 1)
KV_TYPE = "q8_0"              # compressed working memory (K and V); V needs flash attention

TASK_SLOT = 0
SIDE_SLOT = 1
N_SLOTS = 2

DRAFT_MIN_RAM = 11.0 * GIB    # a 12 GB computer reports about 11.5-11.8 GiB (A13: no draft model under 12 GB)
DRAFT_MIN_GAIN = 1.2          # the draft model stays only if it is at least this much faster (A13, measured by X8)
MTP_MIN_GAIN = 1.05           # multi-token prediction costs little memory; keep it when it is clearly faster
HEADROOM = int(2.5 * GIB)     # memory left for the system and apps when a speed-up is judged to fit (as draft_for)

CHECKPOINTS_SMALL = 4         # context checkpoints per slot below 12 GB (llama.cpp's default is 32)
CHECKPOINTS_BIG = 8
CACHE_RAM_SMALL = 0           # MiB for llama-server's prompt store in memory below 12 GB (its default is 8192)
CACHE_RAM_BIG = 1024


def context_size(stored, mem_total):
    """Word-pieces one task may use. `stored` is the "ctx" setting (None when the person never picked one)."""
    try:
        v = int(stored) if stored not in (None, "") else 0
    except (TypeError, ValueError):
        v = 0
    if v > 0:
        return v
    return CTX_SMALL if mem_total and mem_total < SMALL_RAM else CTX_DEFAULT


def big_ram(mem_total):
    return bool(mem_total) and mem_total >= DRAFT_MIN_RAM


def draft_allowed(mem_total):
    """A13: the helper draft model only on computers with 12 GB or more."""
    return big_ram(mem_total)


def memory_args(ctx, mem_total):
    """The command-line part that sets the working memory, the two slots and what may be kept for reuse."""
    big = big_ram(mem_total)
    return ["-c", str(int(ctx) + SIDE_CTX), "-np", str(N_SLOTS), "-kvu", "--kv-unified-per-slot", str(int(ctx)),
            "-ctk", KV_TYPE, "-ctv", KV_TYPE, "-fa", "on",
            "--ctx-checkpoints", str(CHECKPOINTS_BIG if big else CHECKPOINTS_SMALL),
            "--cache-ram", str(CACHE_RAM_BIG if big else CACHE_RAM_SMALL), "--no-cache-idle-slots"]


def speedup_args(draft=None, mtp=0, use_gpu=False):
    """The command-line part for the speed-up the speed check chose: a draft model, or multi-token prediction."""
    out = []
    if draft:
        out += ["-md", draft, "--spec-draft-n-max", "16", "--spec-draft-n-min", "2"]
        if use_gpu:
            out += ["-ngld", "99"]
    elif mtp:
        # --offline: llama.cpp looks for a separate MTP file to download when the model came from a download name;
        # Svareon passes a local file, and this makes sure the engine never goes to the network for one
        out += ["--spec-type", "draft-mtp", "--spec-draft-n-max", str(int(mtp)), "--spec-draft-n-min", "0", "--offline"]
    return out


TURN_MARK = "[For this turn, from Svareon, not from the user]"


def turn_part(extra):
    """What changes each turn (thinkparts.prompt_extra: "\n\n"-joined parts), put after the newest message's words."""
    extra = (extra or "").strip()
    return "\n\n" + TURN_MARK + "\n" + extra if extra else ""


def slot_for(grammar=None, sink=None):
    """A task's own reply goes to the task slot; a call with a sink or a grammar is a side call (plan, summary, card)."""
    return SIDE_SLOT if (sink is not None or grammar) else TASK_SLOT
