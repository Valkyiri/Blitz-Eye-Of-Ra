"""Frozen image encoder via timm (DINOv2 ViT-S/14 by default, weights loaded as safetensors from the Hugging
Face Hub into the local cache). CPU inference, L2-normalised CLS embeddings."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import timm
import torch
from huggingface_hub import hf_hub_download

from eye_of_ra.adapters.image_store import to_pil
from eye_of_ra.domain.images import DecodedImage

DEFAULT_MODEL = "vit_small_patch14_dinov2.lvd142m"
DEFAULT_IMAGE_SIZE = 224
_BATCH = 16
_WEIGHTS_FILE = "model.safetensors"


@dataclass(frozen=True, slots=True)
class ModelAsset:
    repo_id: str
    filename: str
    path: Path
    sha256: str


class TimmEncoder:
    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        image_size: int = DEFAULT_IMAGE_SIZE,
        revision: str | None = None,
    ) -> None:
        """``revision``: the Hugging Face commit to load the weights from (the service passes the pinned one,
        ``Settings.encoder_revision``); ``None`` takes what the repository's main branch names."""
        torch.set_num_threads(max(1, torch.get_num_threads()))
        self._model_name = model_name
        self._image_size = image_size
        # The weights file is resolved once and loaded from that path, so that the file hashed by ``asset``
        # is the file the model was built from (Milestone 11; timm would otherwise resolve it again itself).
        self._weights = Path(
            hf_hub_download(
                repo_id=f"timm/{model_name}",
                filename=_WEIGHTS_FILE,
                revision=revision,
            )
        )
        self._model = timm.create_model(
            model_name,
            pretrained=True,
            num_classes=0,
            img_size=image_size,
            pretrained_cfg_overlay={"source": "", "file": str(self._weights)},
        ).eval()
        # The pretrained config advertises the native 518 px input; the transform must follow the size the
        # model was instantiated with, otherwise the patch embedding rejects the batch.
        config = timm.data.resolve_data_config(  # type: ignore[attr-defined,no-untyped-call]
            {"input_size": (3, image_size, image_size)}, model=self._model
        )
        self._transform = timm.data.create_transform(**config)  # type: ignore[attr-defined]
        self._input_size: tuple[int, ...] = tuple(config["input_size"])

    @property
    def input_size(self) -> tuple[int, ...]:
        return self._input_size

    @property
    def model_id(self) -> str:
        return f"timm:{self._model_name}@{self._image_size}"

    def encode(self, images: Sequence[DecodedImage]) -> list[tuple[float, ...]]:
        vectors: list[tuple[float, ...]] = []
        with torch.inference_mode():
            for start in range(0, len(images), _BATCH):
                batch = torch.stack(
                    [self._transform(to_pil(image)) for image in images[start : start + _BATCH]]
                )
                features = self._model(batch)
                features = torch.nn.functional.normalize(features, dim=1)
                vectors.extend(tuple(float(value) for value in row) for row in features.tolist())
        return vectors

    def asset(self) -> ModelAsset:
        """The weights file the model was built from, and its hash (NFR-6: checksummed weights)."""
        digest = hashlib.sha256(self._weights.read_bytes()).hexdigest()
        return ModelAsset(f"timm/{self._model_name}", _WEIGHTS_FILE, self._weights, digest)
