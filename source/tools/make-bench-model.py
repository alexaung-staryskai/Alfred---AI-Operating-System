#!/usr/bin/env python3
"""Make a full-size stand-in model for benchmarks when no real model can be downloaded.

It has the shape and size of a 4B Qwen3-class model (36 layers, 2560 wide, 32 query heads, 8 key/value heads,
9728 feed-forward) with random weights, written one tensor at a time so it never needs much RAM. Quantize it to
Q4_K_M with llama-quantize. The answers are meaningless, but load time, memory and tokens per second depend only on
the shape and the quantization, not on the weights, so it measures the runtime the way the real model would.
It is not the real Qwen3.5 4B (whose layers are partly linear attention), so treat its numbers as a like-for-like
comparison between Svareon versions, not as the real model's speed.

Needs numpy and llama.cpp's gguf-py (PYTHONPATH=<llama.cpp>/gguf-py).
Usage: make-bench-model.py <llama.cpp>/models/ggml-vocab-qwen2.gguf out-f16.gguf

Licensed under the Apache License, Version 2.0.
"""
import sys

import numpy as np
from gguf import GGUFReader, GGUFValueType, GGUFWriter

vocab_path, out = sys.argv[1], sys.argv[2]
N_EMBD, N_FF, N_LAYER, N_HEAD, N_KV, HEAD = 2560, 9728, 36, 32, 8, 128
r = GGUFReader(vocab_path)


def field(k):
    f = r.fields[k]
    t = f.types[0]
    if t == GGUFValueType.STRING:
        return bytes(f.parts[f.data[0]]).decode("utf-8")
    if t == GGUFValueType.ARRAY:
        if f.types[1] == GGUFValueType.STRING:
            return [bytes(f.parts[i]).decode("utf-8", "replace") for i in f.data]
        return [f.parts[i].tolist()[0] for i in f.data]
    return f.parts[f.data[0]].tolist()[0]


tokens = field("tokenizer.ggml.tokens")
n_vocab = len(tokens)
w = GGUFWriter(out, "qwen3")
w.add_name("Svareon benchmark stand-in 4B (random weights)")
w.add_context_length(32768)
w.add_embedding_length(N_EMBD)
w.add_block_count(N_LAYER)
w.add_feed_forward_length(N_FF)
w.add_head_count(N_HEAD)
w.add_head_count_kv(N_KV)
w.add_key_length(HEAD)
w.add_value_length(HEAD)
w.add_rope_freq_base(1000000.0)
w.add_layer_norm_rms_eps(1e-6)
w.add_file_type(1)
w.add_tokenizer_model(field("tokenizer.ggml.model"))
w.add_tokenizer_pre(field("tokenizer.ggml.pre"))
w.add_token_list(tokens)
w.add_token_types(field("tokenizer.ggml.token_type"))
w.add_token_merges(field("tokenizer.ggml.merges"))
w.add_eos_token_id(field("tokenizer.ggml.eos_token_id"))
w.add_bos_token_id(field("tokenizer.ggml.bos_token_id"))
w.add_add_bos_token(False)
w.add_chat_template(field("tokenizer.chat_template"))

shapes = [("token_embd.weight", (n_vocab, N_EMBD), np.float16), ("output_norm.weight", (N_EMBD,), np.float32)]
for i in range(N_LAYER):
    b = f"blk.{i}."
    shapes += [(b + "attn_norm.weight", (N_EMBD,), np.float32), (b + "ffn_norm.weight", (N_EMBD,), np.float32),
               (b + "attn_q_norm.weight", (HEAD,), np.float32), (b + "attn_k_norm.weight", (HEAD,), np.float32),
               (b + "attn_q.weight", (N_HEAD * HEAD, N_EMBD), np.float16),
               (b + "attn_k.weight", (N_KV * HEAD, N_EMBD), np.float16),
               (b + "attn_v.weight", (N_KV * HEAD, N_EMBD), np.float16),
               (b + "attn_output.weight", (N_EMBD, N_HEAD * HEAD), np.float16),
               (b + "ffn_gate.weight", (N_FF, N_EMBD), np.float16),
               (b + "ffn_up.weight", (N_FF, N_EMBD), np.float16),
               (b + "ffn_down.weight", (N_EMBD, N_FF), np.float16)]
for name, shape, dt in shapes:
    w.add_tensor_info(name, shape, np.dtype(dt), int(np.prod(shape)) * np.dtype(dt).itemsize)
w.write_header_to_file()
w.write_kv_data_to_file()
w.write_ti_data_to_file()
rng = np.random.default_rng(7)
for name, shape, dt in shapes:
    if dt == np.float32:
        a = np.ones(shape, dtype=np.float32)
    else:
        a = (rng.standard_normal(shape, dtype=np.float32) * 0.02).astype(np.float16)
    w.write_tensor_data(a)
w.close()
print("wrote", out, "params", sum(int(np.prod(s)) for _, s, _ in shapes))
