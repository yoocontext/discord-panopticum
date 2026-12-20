import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import (
    dataclass,
    field,
)
from functools import partial
from importlib import import_module
from pathlib import Path
from typing import Any

from modules.intelligence.application.contracts.embedding import (
    SemanticUnavailableError,
    Vector,
)
from modules.intelligence.application.interfaces.encoder import (
    InvalidMediaError,
)
from modules.intelligence.infra.embedding.media import Decoder

logger = logging.getLogger(__name__)


def select_device(
    *,
    torch: Any,
    requested: str,
) -> str:
    if requested == "cpu":
        return "cpu"

    if requested in ("auto", "cuda") and torch.cuda.is_available():
        return "cuda"

    if requested in ("auto", "mps") and torch.backends.mps.is_available():
        return "mps"

    if requested == "auto":
        return "cpu"

    raise SemanticUnavailableError(f"PyTorch device unavailable: {requested}")


@dataclass(kw_only=True)
class Gemma:
    path: Path
    device: str
    tokens: int
    decoder: Decoder
    executor: ThreadPoolExecutor
    _model: Any = field(
        init=False,
        default=None,
    )
    _tokenizer: Any = field(
        init=False,
        default=None,
    )
    _processor: Any = field(
        init=False,
        default=None,
    )

    async def texts(
        self,
        *,
        texts: list[str],
        query: bool,
    ) -> list[Vector]:
        prefix = (
            "task: search result | query: " if query else "title: none | text: "
        )

        return await self._run(texts=[prefix + t for t in texts])

    async def visual(
        self,
        *,
        data: bytes,
        video: bool,
    ) -> Vector:
        values = await self._run(
            data=data,
            video=video,
        )

        return values[0]

    async def _run(
        self,
        **kwargs: Any,
    ) -> list[Vector]:
        try:
            return await asyncio.get_running_loop().run_in_executor(
                self.executor, partial(self._encode, **kwargs)
            )

        except (InvalidMediaError, SemanticUnavailableError):
            raise

        except Exception as error:
            raise SemanticUnavailableError(
                "Local embedding unavailable"
            ) from error

    def _load(
        self,
        *,
        torch: Any,
    ) -> None:
        device = select_device(
            torch=torch,
            requested=self.device,
        )
        dtype = torch.float32 if device == "cpu" else torch.bfloat16

        if device == "cuda" and not torch.cuda.is_bf16_supported():
            dtype = torch.float32

        transformers: Any = import_module("transformers")
        processor: Any = import_module(
            "transformers.models.gemma4.image_processing_pil_gemma4"
        )
        self._processor = processor.Gemma4ImageProcessorPil(max_soft_tokens=70)
        self._tokenizer = transformers.AutoTokenizer.from_pretrained(
            self.path,
            local_files_only=True,
        )
        model = transformers.AutoModel.from_pretrained(
            self.path,
            local_files_only=True,
            attn_implementation="eager",
            dtype=dtype,
        )

        if model.config.model_type != "embedding_gemma2":
            raise ValueError("Expected EmbeddingGemma 2")

        self._model = model.eval().to(device)
        logger.info("EmbeddingGemma 2 loaded on %s (%s)", device, dtype)

    def _encode(
        self,
        *,
        texts: list[str] | None = None,
        data: bytes | None = None,
        video: bool = False,
    ) -> list[Vector]:
        torch: Any = import_module("torch")

        if self._model is None:
            self._load(torch=torch)

        with torch.inference_mode():
            if data is not None:
                frames = self.decoder.images(
                    data=data,
                    video=video,
                )
                vectors = self._frames(
                    torch=torch,
                    frames=frames,
                )

                pooled = vectors.mean(0, keepdim=True)

            else:
                tokens = self._tokenizer(
                    texts,
                    return_tensors="pt",
                    padding=True,
                    truncation=True,
                    max_length=self.tokens,
                    return_token_type_ids=False,
                )
                pooled = self._pool(tokens=tokens)

            output = torch.nn.functional.normalize(pooled, dim=-1).cpu()

            if (
                output.shape[1] != 768
                or not torch.isfinite(output).all()
                or (output.norm(dim=1) < 0.99).any()
            ):
                raise ValueError("Invalid output")

            return [tuple(row) for row in output.tolist()]

    def _frames(
        self,
        *,
        torch: Any,
        frames: list[Any],
    ) -> Any:
        if self._model.device.type == "cuda":
            return self._images(frames=frames)

        return torch.cat([self._images(frames=[f]) for f in frames])

    def _images(
        self,
        *,
        frames: list[Any],
    ) -> Any:
        values = self._processor(
            images=frames,
            return_tensors="pt",
        )

        # the decoder scales all frames of a clip to the same size
        count = int(values.pop("num_soft_tokens_per_image")[0])
        t = self._tokenizer
        prompt = (
            "title: none | text: "
            + t.boi_token
            + t.image_token * count
            + t.eoi_token
        )
        tokens = t(
            [prompt] * len(frames),
            return_tensors="pt",
            return_token_type_ids=False,
        )
        values["pixel_values"] = values["pixel_values"].to(self._model.dtype)
        tokens.update(values)

        return self._pool(tokens=tokens)

    def _pool(
        self,
        *,
        tokens: Any,
    ) -> Any:
        tokens = tokens.to(self._model.device)
        hidden = self._model(**tokens).last_hidden_state.float()
        mask = tokens.attention_mask.unsqueeze(-1)

        return (hidden * mask).sum(dim=1) / mask.sum(dim=1)
