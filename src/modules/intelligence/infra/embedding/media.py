import json
import math
import subprocess
from dataclasses import dataclass
from importlib import import_module
from io import BytesIO
from tempfile import TemporaryFile
from typing import Any

from modules.intelligence.application.interfaces.encoder import (
    InvalidMediaError,
)


@dataclass(kw_only=True)
class Decoder:
    max_pixels: int
    max_seconds: int
    frames: int
    timeout: float

    def images(
        self,
        *,
        data: bytes,
        video: bool,
    ) -> list[Any]:
        image: Any = import_module("PIL.Image")

        try:
            if video:
                return self._frames(
                    data=data,
                    image=image,
                )

            with image.open(
                BytesIO(data), formats=["JPEG", "PNG", "WEBP"]
            ) as item:
                if item.width * item.height > self.max_pixels:
                    raise InvalidMediaError()

                return [item.convert("RGB")]

        except (
            ValueError,
            KeyError,
            IndexError,
            OSError,
            subprocess.SubprocessError,
            image.DecompressionBombError,
        ) as error:
            raise InvalidMediaError() from error

    def _frames(
        self,
        *,
        data: bytes,
        image: Any,
    ) -> list[Any]:
        # only the anonymous input descriptor is available to demuxers
        options = [
            "-v",
            "error",
            "-protocol_whitelist",
            "fd",
            "-format_whitelist",
            "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm",
            "-max_alloc",
            str(self.max_pixels * 8),
            "-max_pixels",
            str(self.max_pixels),
            "-threads",
            "1",
        ]

        with TemporaryFile() as stream:
            stream.write(data)
            stream.seek(0)
            probe = subprocess.run(
                [
                    "ffprobe",
                    *options,
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=width,height:format=duration",
                    "-of",
                    "json",
                    "fd:",
                ],
                stdin=stream,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=self.timeout,
            )
            info = json.loads(probe.stdout)
            duration = float(info["format"]["duration"])
            track = info["streams"][0]

            if (
                not 0 < duration <= self.max_seconds
                or track["width"] * track["height"] > self.max_pixels
            ):
                raise InvalidMediaError()

            count = min(self.frames, math.ceil(duration))
            filters = (
                f"fps={count / duration},scale=384:384:"
                "force_original_aspect_ratio=decrease,pad=384:384:(ow-iw)/2:(oh-ih)/2"
            )
            stream.seek(0)
            result = subprocess.run(
                [
                    "ffmpeg",
                    *options,
                    "-i",
                    "fd:",
                    "-map",
                    "0:v:0",
                    "-an",
                    "-sn",
                    "-vf",
                    filters,
                    "-frames:v",
                    str(count),
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ],
                stdin=stream,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=self.timeout,
            )

        stride = 384 * 384 * 3

        if len(result.stdout) != stride * count:
            raise InvalidMediaError()

        return [
            image.frombytes("RGB", (384, 384), result.stdout[i : i + stride])
            for i in range(0, len(result.stdout), stride)
        ]
