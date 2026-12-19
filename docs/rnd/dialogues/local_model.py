"""Offline text-only EmbeddingGemma 2 inference. Do not persist vectors."""

import sys
from pathlib import Path

import numpy as np
import torch
from transformers import (
    AutoModel,
    AutoTokenizer,
)


def encode(
    *,
    texts: set[str],
    prefix: str = "task: sentence similarity | query: ",
    model: Path,
    device: str,
    max_length: int = 96,
) -> dict[str, np.ndarray]:
    encoder = AutoModel.from_pretrained(
        model,
        local_files_only=True,
        dtype=torch.bfloat16 if device == "mps" else torch.float32,
        attn_implementation="eager",
    )

    assert encoder.config.model_type == "embedding_gemma2"
    encoder.eval()
    encoder.to(device)
    tokenizer = AutoTokenizer.from_pretrained(model, local_files_only=True)
    inputs = sorted(texts - {""}, key=lambda s: (len(s), s))
    result = {"": np.zeros(768, dtype=np.float32)}
    print("Local texts", len(inputs), file=sys.stderr)

    with torch.inference_mode():
        for start in range(0, len(inputs), 48):
            batch = inputs[start : start + 48]

            tokens = tokenizer(
                [prefix + s for s in batch],
                return_tensors="pt",
                padding=True,
                truncation=True,
                max_length=max_length,
                return_token_type_ids=False,
            )

            tokens = tokens.to(device)
            hidden = encoder(**tokens).last_hidden_state.float()
            mask = tokens.attention_mask.unsqueeze(-1)
            pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1)

            normalized = torch.nn.functional.normalize(
                pooled,
                dim=-1,
                p=2,
            )

            values = normalized.cpu().numpy()
            assert values.shape == (len(batch), 768)
            assert np.allclose(np.linalg.norm(values, axis=1), 1, atol=1e-4)
            result.update(zip(batch, values, strict=True))

            if start % 960 == 0:
                print(start + len(batch), file=sys.stderr)

    return result
