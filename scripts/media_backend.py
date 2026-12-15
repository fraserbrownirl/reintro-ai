#!/usr/bin/env python3
"""Still-generation backend seam — fal.ai FLUX.1 Kontext Pro.

Public contract (one image in, one image out):

    generate_still(prompt, reference_images, aspect_ratio="16:9", seed=None) -> bytes

Multi-reference plates (1+ paths in `reference_images`) hit
`fal-ai/flux-pro/kontext/multi` with `image_urls`, `enhance_prompt: false`,
`aspect_ratio`, `output_format: "png"`, and `seed`. Unpeopled anchors with no
reference images hit `fal-ai/flux-pro/kontext/text-to-image` on the same model
family with the same parameters.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Sequence

FAL_KONTEXT_MULTI_URL = "https://fal.run/fal-ai/flux-pro/kontext/multi"
FAL_KONTEXT_T2I_URL = "https://fal.run/fal-ai/flux-pro/kontext/text-to-image"


class MissingApiKeyError(RuntimeError):
    """Raised when FAL_KEY is absent from the environment."""


class MediaBackendError(RuntimeError):
    """Raised when the remote image backend fails or returns invalid output."""


def require_fal_key(api_key: str | None = None) -> str:
    key = (api_key if api_key is not None else os.environ.get("FAL_KEY", "")).strip()
    if not key:
        raise MissingApiKeyError(
            "FAL_KEY is not set — export FAL_KEY before running render_stills.py"
        )
    return key


def _sniff_mime(raw: bytes, filename: str) -> str:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    mime, _ = mimetypes.guess_type(filename)
    return mime if mime and mime.startswith("image/") else "image/png"


_MAX_RAW_REF_BYTES = 250_000


def _encode_reference(ref: str | Path) -> str:
    """Encode a local image file as a base64 data URI, or pass through an HTTP(S) URL.

    Large local PNG references (>250 KB) are re-encoded in memory as high-quality
    JPEG so multi-reference JSON payloads stay well below fal's 4 MB request cap.
    """
    raw = str(ref)
    if raw.startswith(("http://", "https://", "data:")):
        return raw
    path = Path(ref)
    if not path.is_file():
        raise FileNotFoundError(f"missing reference image: {path}")
    data = path.read_bytes()
    mime = _sniff_mime(data, path.name)
    if len(data) > _MAX_RAW_REF_BYTES and mime != "image/jpeg":
        try:
            import io
            from PIL import Image

            with Image.open(io.BytesIO(data)) as im:
                buf = io.BytesIO()
                im.convert("RGB").save(buf, format="JPEG", quality=90, optimize=True)
                data = buf.getvalue()
                mime = "image/jpeg"
        except Exception:
            pass
    b64 = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{b64}"


def build_fal_request(
    prompt: str,
    reference_images: Sequence[str | Path],
    *,
    aspect_ratio: str = "16:9",
    seed: int | None = None,
) -> tuple[str, dict]:
    """Build `(endpoint_url, json_payload)` for fal FLUX.1 Kontext Pro."""
    payload: dict = {
        "prompt": prompt,
        "aspect_ratio": aspect_ratio,
        "enhance_prompt": False,
        "output_format": "png",
        "safety_tolerance": "5",
    }
    if seed is not None:
        payload["seed"] = int(seed)
    refs = list(reference_images or [])
    if refs:
        payload["image_urls"] = [_encode_reference(r) for r in refs]
        return FAL_KONTEXT_MULTI_URL, payload
    return FAL_KONTEXT_T2I_URL, payload


def _decode_image_url(
    url: str,
    *,
    timeout_s: float,
    opener: Callable[..., object],
) -> bytes:
    if url.startswith("data:"):
        header, _, b64 = url.partition(",")
        if not b64:
            raise MediaBackendError(f"malformed data URI from fal: {header[:60]}")
        return base64.b64decode(b64)
    req = urllib.request.Request(url, method="GET")
    try:
        with opener(req, timeout=timeout_s) as resp:  # type: ignore[union-attr]
            data = resp.read()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:400]
        raise MediaBackendError(
            f"failed to download fal image ({exc.code}): {body}"
        ) from exc
    except urllib.error.URLError as exc:
        raise MediaBackendError(f"failed to download fal image: {exc}") from exc
    if not data:
        raise MediaBackendError(f"empty image payload downloaded from {url}")
    return data


def generate_still(
    prompt: str,
    reference_images: Sequence[str | Path],
    aspect_ratio: str = "16:9",
    seed: int | None = None,
    *,
    api_key: str | None = None,
    timeout_s: float = 180.0,
    opener: Callable[..., object] = urllib.request.urlopen,
) -> bytes:
    """Generate one still image via fal.ai FLUX.1 Kontext Pro and return raw bytes."""
    key = require_fal_key(api_key)
    endpoint, payload = build_fal_request(
        prompt,
        reference_images,
        aspect_ratio=aspect_ratio,
        seed=seed,
    )
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={
            "Authorization": f"Key {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    last_exc: Exception | None = None
    raw = b""
    for attempt in range(3):
        try:
            with opener(req, timeout=timeout_s) as resp:  # type: ignore[union-attr]
                raw = resp.read()
            last_exc = None
            break
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:500]
            if exc.code >= 500 and attempt < 2:
                import time

                time.sleep(1.5 * (attempt + 1))
                last_exc = MediaBackendError(
                    f"fal request failed ({exc.code}) on {endpoint}: {err_body}"
                )
                continue
            raise MediaBackendError(
                f"fal request failed ({exc.code}) on {endpoint}: {err_body}"
            ) from exc
        except (urllib.error.URLError, OSError) as exc:
            if attempt < 2:
                import time

                time.sleep(1.5 * (attempt + 1))
                last_exc = MediaBackendError(f"fal request failed on {endpoint}: {exc}")
                continue
            raise MediaBackendError(f"fal request failed on {endpoint}: {exc}") from exc
    if last_exc is not None:
        raise last_exc

    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MediaBackendError(f"invalid JSON from {endpoint}: {exc}") from exc

    nsfw = parsed.get("has_nsfw_concepts")
    if isinstance(nsfw, list) and nsfw and nsfw[0]:
        raise MediaBackendError(
            f"fal safety filter returned a blanked image (has_nsfw_concepts={nsfw!r})"
        )
    images = parsed.get("images") or []
    if not images or not isinstance(images[0], dict) or not images[0].get("url"):
        raise MediaBackendError(
            f"fal response missing images[0].url: {json.dumps(parsed)[:400]}"
        )
    return _decode_image_url(
        str(images[0]["url"]), timeout_s=timeout_s, opener=opener
    )
