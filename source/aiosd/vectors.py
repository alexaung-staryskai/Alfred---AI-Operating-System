"""Meaning search: an embedding model in its own llama-server, vectors in SQLite.

  * Embedder runs llama-server --embedding on a second port with a small embedding
    model (Qwen3-Embedding 0.6B or all-MiniLM-L6-v2) when one is installed.
  * Vectors are kept in a plain SQLite table. When the sqlite-vec extension loads,
    distances are computed in C (vec_distance_cosine); otherwise in Python.
  * hybrid() merges keyword (FTS5) ranks and meaning ranks with reciprocal rank fusion.

Licensed under the Apache License, Version 2.0.
"""
import json
import math
import os
import signal
import struct
import subprocess
import threading
import time
import urllib.request

import enginelife

VEC_EXT = os.environ.get("AIOS_SQLITE_VEC", "/opt/aios/lib/vec0")
EMBED_HINTS = ("embed", "minilm", "bge-", "e5-", "gte-", "nomic")


def is_embedding_model(path):
    n = os.path.basename(path).lower()
    return any(h in n for h in EMBED_HINTS)


def pack(vec):
    return struct.pack(f"{len(vec)}f", *vec)


def unpack(blob):
    return list(struct.unpack(f"{len(blob) // 4}f", blob))


def normalize(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def load_vec(db):
    """Try to load sqlite-vec into this connection. Returns True when it loaded."""
    try:
        db.enable_load_extension(True)
        db.load_extension(VEC_EXT)
        db.enable_load_extension(False)
        db.execute("SELECT vec_version()").fetchone()
        return True
    except Exception:  # noqa: BLE001
        return False


class Embedder:
    def __init__(self, llama_bin, port, log_path, threads=2):
        self.bin = llama_bin
        self.port = port
        self.log_path = log_path
        self.threads = threads
        self.proc = None
        self.model = None
        self.status = "none"     # none | loading | ready | error
        self.error = ""
        self.lock = threading.RLock()

    def name(self):
        return os.path.basename(self.model) if self.model else ""

    def start(self, path):
        with self.lock:
            self.stop()
            if not os.path.isfile(self.bin):
                self.status, self.error = "error", "llama-server not found"
                return False
            self.model, self.status, self.error = path, "loading", ""
            args = [self.bin, "-m", path, "--embedding", "--host", "127.0.0.1", "--port", str(self.port),
                    "-c", "2048", "-b", "2048", "-ub", "2048", "-t", str(self.threads), "--no-webui", "-np", "1"]
            enginelife.prepare(self.log_path, self.port, self.bin)     # v0.8.2: none left from before (EN-2), log capped
            logf = open(self.log_path, "ab")
            self.proc = enginelife.popen(args, self.port, self.log_path, stdout=logf, stderr=subprocess.STDOUT,
                                         start_new_session=True)
            threading.Thread(target=self._wait, args=(self.proc,), daemon=True).start()
            return True

    def _wait(self, proc):
        t0 = time.time()
        while proc is self.proc:
            if proc.poll() is not None:
                self.status, self.error = "error", "The embedding model stopped."
                return
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2) as r:
                    if r.status == 200:
                        self.status = "ready"
                        return
            except Exception:  # noqa: BLE001
                pass
            if time.time() - t0 > 600:
                self.status, self.error = "error", "The embedding model took too long to load."
                return
            time.sleep(0.5)

    def stop(self):
        with self.lock:
            p, self.proc = self.proc, None
            if p and p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                    p.wait(timeout=10)
                except Exception:  # noqa: BLE001
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except Exception:  # noqa: BLE001
                        pass
            self.status = "none"

    def embed(self, texts):
        """Return one normalized vector per text, or None when no embedder is ready."""
        if self.status != "ready" or not texts:
            return None
        body = json.dumps({"input": [t[:2000] for t in texts]}).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/embeddings", data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.load(r)
        rows = sorted(data.get("data", []), key=lambda d: d.get("index", 0))
        return [normalize(d["embedding"]) for d in rows]


class VectorIndex:
    """Vectors for notes and skills, keyed by (kind, ref), stamped with the model name."""

    def __init__(self, store):
        self.s = store
        with self.s.lock:
            self.vec = load_vec(self.s.db)
            self.s.db.execute("CREATE TABLE IF NOT EXISTS embeddings(kind TEXT, ref TEXT, model TEXT, dim INTEGER, "
                              "vec BLOB, PRIMARY KEY(kind, ref))")
            self.s.db.commit()

    def put(self, kind, ref, model, vec):
        self.s.x("INSERT OR REPLACE INTO embeddings(kind,ref,model,dim,vec) VALUES(?,?,?,?,?)",
                 (kind, str(ref), model, len(vec), pack(vec)))

    def drop(self, kind, ref):
        self.s.x("DELETE FROM embeddings WHERE kind=? AND ref=?", (kind, str(ref)))

    def have(self, kind, model):
        return {r["ref"] for r in self.s.q("SELECT ref FROM embeddings WHERE kind=? AND model=?", (kind, model))}

    def get(self, kind, ref, model):
        r = self.s.q("SELECT vec FROM embeddings WHERE kind=? AND ref=? AND model=?", (kind, str(ref), model), one=True)
        return unpack(r["vec"]) if r else None

    def search(self, kind, model, qvec, k=10):
        """Nearest refs by cosine distance (0 = same meaning)."""
        if self.vec:
            try:
                rows = self.s.q("SELECT ref, vec_distance_cosine(vec, ?) AS d FROM embeddings "
                                "WHERE kind=? AND model=? AND dim=? ORDER BY d LIMIT ?",
                                (pack(qvec), kind, model, len(qvec), k))
                return [(r["ref"], r["d"]) for r in rows]
            except Exception:  # noqa: BLE001
                pass
        out = []
        for r in self.s.q("SELECT ref, vec FROM embeddings WHERE kind=? AND model=? AND dim=?", (kind, model, len(qvec))):
            v = unpack(r["vec"])
            out.append((r["ref"], 1.0 - sum(a * b for a, b in zip(v, qvec))))
        out.sort(key=lambda x: x[1])
        return out[:k]


def rrf(*ranked_lists, k=60):
    """Reciprocal rank fusion: merge several best-first lists of ids into one."""
    score = {}
    for lst in ranked_lists:
        for i, ref in enumerate(lst):
            score[ref] = score.get(ref, 0.0) + 1.0 / (k + i + 1)
    return [r for r, _ in sorted(score.items(), key=lambda x: -x[1])]
