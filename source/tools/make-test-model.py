#!/usr/bin/env python3
"""Make a tiny random-weight GGUF model for testing the pipeline offline.

It loads in llama-server, takes chat requests and streams tokens, but the text is
meaningless (the weights are random). Use it only to test that the OS, the model
runtime and Agent-OS work together when no real model can be downloaded.

Needs: pip install numpy gguf   (gguf is in llama.cpp/gguf-py)
Usage: make-test-model.py <llama.cpp>/models/ggml-vocab-qwen2.gguf out.gguf [seed] [name]
"""
import sys

import numpy as np
from gguf import GGUFReader, GGUFWriter, GGMLQuantizationType, GGUFValueType

vocab_path, out = sys.argv[1], sys.argv[2]
seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
name = sys.argv[4] if len(sys.argv) > 4 else "AIOS test tiny"

r = GGUFReader(vocab_path)


def field(k):
    f = r.fields[k]
    t = f.types[0]
    if t == GGUFValueType.STRING:
        return bytes(f.parts[f.data[0]]).decode("utf-8")
    if t == GGUFValueType.ARRAY:
        if f.types[1] == GGUFValueType.STRING:
            return [bytes(f.parts[i]).decode("utf-8", "replace") for i in f.data]
        return [int(f.parts[i][0]) for i in f.data]
    return f.parts[f.data[0]][0].item()


tokens = field("tokenizer.ggml.tokens")
n_vocab = len(tokens)
n_embd, n_ff, n_layer, n_head = 64, 128, 2, 4

w = GGUFWriter(out, "llama")
w.add_name(name)
w.add_context_length(8192)
w.add_embedding_length(n_embd)
w.add_block_count(n_layer)
w.add_feed_forward_length(n_ff)
w.add_head_count(n_head)
w.add_head_count_kv(n_head)
w.add_rope_dimension_count(n_embd // n_head)
w.add_layer_norm_rms_eps(1e-6)
w.add_file_type(1)
w.add_tokenizer_model(field("tokenizer.ggml.model"))
w.add_tokenizer_pre(field("tokenizer.ggml.pre"))
w.add_token_list(tokens)
w.add_token_types(field("tokenizer.ggml.token_type"))
w.add_token_merges(field("tokenizer.ggml.merges"))
w.add_eos_token_id(field("tokenizer.ggml.eos_token_id"))
w.add_bos_token_id(field("tokenizer.ggml.bos_token_id"))
w.add_pad_token_id(field("tokenizer.ggml.padding_token_id"))
w.add_add_bos_token(False)
w.add_chat_template(field("tokenizer.chat_template"))

rng = np.random.default_rng(seed)


def t(name, shape, scale=0.02):
    w.add_tensor(name, (rng.standard_normal(shape) * scale).astype(np.float16))


t("token_embd.weight", (n_vocab, n_embd), 1.0)
w.add_tensor("output_norm.weight", np.ones(n_embd, dtype=np.float32))
t("output.weight", (n_vocab, n_embd), 1.0)
for i in range(n_layer):
    w.add_tensor(f"blk.{i}.attn_norm.weight", np.ones(n_embd, dtype=np.float32))
    w.add_tensor(f"blk.{i}.ffn_norm.weight", np.ones(n_embd, dtype=np.float32))
    for nm in ("attn_q", "attn_k", "attn_v", "attn_output"):
        t(f"blk.{i}.{nm}.weight", (n_embd, n_embd))
    t(f"blk.{i}.ffn_gate.weight", (n_ff, n_embd))
    t(f"blk.{i}.ffn_up.weight", (n_ff, n_embd))
    t(f"blk.{i}.ffn_down.weight", (n_embd, n_ff))

w.write_header_to_file()
w.write_kv_data_to_file()
w.write_tensors_to_file()
w.close()
print("wrote", out)
