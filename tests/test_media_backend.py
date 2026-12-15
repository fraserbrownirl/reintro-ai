"""Mocked HTTP tests for media_backend.py (fal Kontext multi) and render_stills.py."""

from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from PIL import Image

import media_backend
import render_stills

ROOT = Path(__file__).resolve().parents[1]


def _png_bytes(color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 36), color).save(buf, format="PNG")
    return buf.getvalue()


def _write_png(path: Path, color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_png_bytes(color))


class _FakeResp:
    def __init__(self, body: bytes):
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# --- media_backend: fal-ai/flux-pro/kontext/multi request contract ----------


def test_fal_multi_request_body_carries_multiple_refs_no_enhance_16_9_and_seed(tmp_path: Path):
    anchor = tmp_path / "plate_S2_1.png"
    canonical = tmp_path / "canonical.png"
    _write_png(anchor, (100, 110, 120))
    _write_png(canonical, (80, 40, 120))
    expected_out = _png_bytes((20, 30, 40))

    seen: list[tuple[str, str, dict, bytes | None]] = []

    def fake_urlopen(req, timeout=None):
        seen.append((req.get_method(), req.full_url, dict(req.header_items()), req.data))
        if req.get_method() == "POST":
            return _FakeResp(
                json.dumps({"images": [{"url": "https://cdn.fal.test/out.png"}]}).encode()
            )
        return _FakeResp(expected_out)

    got = media_backend.generate_still(
        "Wide shot of the crossing. Match Gladias's robe to Gladias's reference image.",
        [anchor, canonical],
        aspect_ratio="16:9",
        seed=4242,
        api_key="test-fal-key",
        opener=fake_urlopen,
    )

    assert got == expected_out
    assert len(seen) == 2

    method, url, headers, raw_body = seen[0]
    assert method == "POST"
    assert url == media_backend.FAL_KONTEXT_MULTI_URL
    assert headers["Authorization"] == "Key test-fal-key"
    body = json.loads(raw_body.decode("utf-8"))
    assert body["enhance_prompt"] is False
    assert body["aspect_ratio"] == "16:9"
    assert body["seed"] == 4242
    assert body["output_format"] == "png"
    assert len(body["image_urls"]) == 2
    assert all(u.startswith("data:image/png;base64,") for u in body["image_urls"])
    assert base64.b64decode(body["image_urls"][0].split(",", 1)[1]) == anchor.read_bytes()
    assert base64.b64decode(body["image_urls"][1].split(",", 1)[1]) == canonical.read_bytes()

    assert seen[1][0] == "GET"
    assert seen[1][1] == "https://cdn.fal.test/out.png"


def test_fal_unpeopled_anchor_without_refs_uses_kontext_t2i():
    expected_out = _png_bytes((50, 60, 70))
    seen_reqs = []

    def fake_urlopen(req, timeout=None):
        seen_reqs.append((req.full_url, json.loads(req.data.decode("utf-8"))))
        b64 = base64.b64encode(expected_out).decode("ascii")
        return _FakeResp(
            json.dumps({"images": [{"url": f"data:image/png;base64,{b64}"}]}).encode()
        )

    got = media_backend.generate_still(
        "Dim concrete tunnel sloping downward.",
        [],
        aspect_ratio="16:9",
        seed=7,
        api_key="test-fal-key",
        opener=fake_urlopen,
    )
    assert got == expected_out
    assert len(seen_reqs) == 1
    url, body = seen_reqs[0]
    assert url == media_backend.FAL_KONTEXT_T2I_URL
    assert "image_urls" not in body
    assert body["enhance_prompt"] is False
    assert body["aspect_ratio"] == "16:9"
    assert body["seed"] == 7


def test_nsfw_blanked_output_raises_media_error():
    def fake_urlopen(req, timeout=0):
        return _FakeResp(
            json.dumps(
                {
                    "images": [{"url": "https://fal.media/files/black.png"}],
                    "has_nsfw_concepts": [True],
                }
            ).encode()
        )

    with pytest.raises(media_backend.MediaBackendError, match="has_nsfw_concepts"):
        media_backend.generate_still(
            "a portrait",
            [],
            api_key="fal-test-key",
            opener=fake_urlopen,
        )


def test_missing_fal_key_fails_loudly_nonzero(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("FAL_KEY", raising=False)
    with pytest.raises(media_backend.MissingApiKeyError, match="FAL_KEY"):
        media_backend.generate_still("a street", [], aspect_ratio="16:9", seed=1)

    plates = tmp_path / "ch01_plates.yaml"
    plates.write_text(
        yaml.safe_dump(
            {
                "plates": [
                    {
                        "id": "plate_S1_1",
                        "scene": "sc_a",
                        "anchor": True,
                        "prompt": "A quiet street.",
                        "reference_images": [],
                        "still_path": str(tmp_path / "stills" / "plate_S1_1.png"),
                    }
                ]
            }
        )
    )
    env = {k: v for k, v in os.environ.items() if k != "FAL_KEY"}
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "render_stills.py"), "--plates", str(plates)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=env,
    )
    assert proc.returncode != 0
    assert "FAL_KEY" in (proc.stdout + proc.stderr)


# --- render_stills: wave ordering, resume, free-roll refusal, atomic write --


def _make_scene_fixture(tmp_path: Path) -> tuple[Path, Path]:
    work = tmp_path / "works" / "book"
    canonical = work / "refs" / "gladias" / "canonical.png"
    _write_png(canonical, (80, 40, 120))
    plates_path = work / "movie" / "ch01_plates.yaml"
    plates_path.parent.mkdir(parents=True, exist_ok=True)
    plates_path.write_text(
        yaml.safe_dump(
            {
                "package_id": "ch01_plates",
                "plates": [
                    {
                        "id": "plate_S2_1",
                        "source_unit_n": 2,
                        "scene": "sc_sidewalk",
                        "anchor": True,
                        "prompt": "Gladias walks the shop street.",
                        "reference_images": ["works/book/refs/gladias/canonical.png"],
                        "still_path": "works/book/out/ch01/stills/plate_S2_1.png",
                        "aspect_ratio": "16:9",
                    },
                    {
                        "id": "plate_S4_1",
                        "source_unit_n": 4,
                        "scene": "sc_sidewalk",
                        "anchor": False,
                        "derived_from": "plate_S2_1",
                        "derivation": "wider",
                        "prompt": "Wider shot of the crossing.",
                        "reference_images": [
                            "works/book/out/ch01/stills/plate_S2_1.png",
                            "works/book/refs/gladias/canonical.png",
                        ],
                        "still_path": "works/book/out/ch01/stills/plate_S4_1.png",
                        "aspect_ratio": "16:9",
                    },
                    {
                        "id": "source_fig_01",
                        "source_unit_n": 8,
                        "inventory_kind": "source_figure",
                        "still_path": "works/book/out/ch01/stills/source_fig_01.png",
                    },
                ],
            }
        )
    )
    return work, plates_path


def test_runner_renders_anchors_before_derivations_and_is_resumable(tmp_path: Path):
    work, plates_path = _make_scene_fixture(tmp_path)
    calls: list[tuple[str, list[str], int | None]] = []

    def fake_gen(prompt, refs, aspect_ratio="16:9", seed=None):
        ref_names = [Path(r).name for r in refs]
        for r in refs:
            assert Path(r).is_file(), f"ref must exist on disk before call: {r}"
        calls.append((prompt, ref_names, seed))
        return _png_bytes((30 + len(calls) * 20, 40, 50))

    res = render_stills.render_plates(
        plates_path,
        repo_root=tmp_path,
        workers=2,
        base_seed=10,
        generator=fake_gen,
        check_key=False,
    )
    assert res["waves"] == 2
    assert res["rendered"] == ["plate_S2_1", "plate_S4_1"]
    assert res["skipped"] == []
    assert calls[0][1] == ["canonical.png"]
    assert calls[1][1] == ["plate_S2_1.png", "canonical.png"]
    assert calls[0][2] != calls[1][2]  # distinct deterministic seeds

    # Second run skips every delivered still without calling the backend.
    res2 = render_stills.render_plates(
        plates_path,
        repo_root=tmp_path,
        workers=2,
        base_seed=10,
        generator=fake_gen,
        check_key=False,
    )
    assert res2["rendered"] == []
    assert res2["skipped"] == ["plate_S2_1", "plate_S4_1"]
    assert len(calls) == 2


def test_runner_refuses_free_roll_and_blocked_subset_and_cleans_failed_writes(tmp_path: Path):
    work, plates_path = _make_scene_fixture(tmp_path)

    # Subset naming a derivation without its anchor on disk fails loudly.
    with pytest.raises(RuntimeError, match="blocked on missing reference"):
        render_stills.render_plates(
            plates_path,
            repo_root=tmp_path,
            subset=["plate_S4_1"],
            generator=lambda *a, **kw: _png_bytes((1, 2, 3)),
            check_key=False,
        )

    # Free-roll derivation lacking the scene root still is refused before calling backend.
    bad_plates = tmp_path / "bad_plates.yaml"
    bad_plates.write_text(
        yaml.safe_dump(
            {
                "plates": [
                    {
                        "id": "plate_S2_1",
                        "source_unit_n": 2,
                        "scene": "sc_sidewalk",
                        "anchor": True,
                        "prompt": "Anchor.",
                        "reference_images": [],
                        "still_path": "works/book/out/ch01/stills/plate_S2_1.png",
                    },
                    {
                        "id": "plate_S4_1",
                        "source_unit_n": 4,
                        "scene": "sc_sidewalk",
                        "anchor": False,
                        "prompt": "Free roll without anchor.",
                        "reference_images": [],
                        "still_path": "works/book/out/ch01/stills/plate_S4_1.png",
                    },
                ]
            }
        )
    )
    with pytest.raises(RuntimeError, match="free-roll"):
        render_stills.render_plates(
            bad_plates,
            repo_root=tmp_path,
            generator=lambda *a, **kw: _png_bytes((1, 2, 3)),
            check_key=False,
        )

    # Failed backend leaves no partial file or temp file on disk.
    def boom(*a, **kw):
        raise media_backend.MediaBackendError("simulated 500")

    with pytest.raises(media_backend.MediaBackendError):
        render_stills.render_plates(
            plates_path,
            repo_root=tmp_path,
            subset=["plate_S2_1"],
            workers=1,
            generator=boom,
            check_key=False,
        )
    stills_dir = work / "out" / "ch01" / "stills"
    assert not stills_dir.exists() or list(stills_dir.iterdir()) == []


def test_rail_stills_stage_is_script_running_render_stills():
    rail = yaml.safe_load((ROOT / "config" / "rail.yaml").read_text())
    stills = next(s for s in rail["stages"] if s["id"] == "stills")
    assert stills["actor"] == "script"
    assert "scripts/render_stills.py" in stills["command"]


def test_jpeg_bytes_with_png_filename_encode_as_image_jpeg(tmp_path: Path):
    fake_png = tmp_path / "canonical.png"
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), (80, 40, 120)).save(buf, format="JPEG")
    fake_png.write_bytes(buf.getvalue())
    _url, payload = media_backend.build_fal_request("test", [fake_png])
    assert payload["image_urls"][0].startswith("data:image/jpeg;base64,")


def test_bible_visual_tag_and_single_person_ots_guard(tmp_path: Path):
    import derivation
    import plate_character_refs as pcr
    import validate_plate_derivation as vpd

    bible = tmp_path / "data" / "characters" / "gladias_bible.yaml"
    bible.parent.mkdir(parents=True)
    bible.write_text(
        yaml.safe_dump(
            {
                "character": "gladias",
                "invented_locked": {
                    "signature_silhouette": (
                        "Invented. Dark purple hooded privacy robe down to the ankles, "
                        "black gloves — no street clothes under it."
                    )
                },
            }
        )
    )
    tag = pcr.character_visual_tag("gladias", tmp_path)
    assert "Dark purple hooded privacy robe" in tag
    assert "street clothes" not in tag
    ground = derivation.reference_grounding(["gladias"], has_scene_ref=True, char_tags={"gladias": tag})
    assert "Dark purple hooded privacy robe" in ground

    locks = tmp_path / "locks.yaml"
    locks.write_text(
        yaml.safe_dump(
            {
                "scenes": [
                    {
                        "id": "sc_t",
                        "units": [1, 5],
                        "place": "A dim concrete tunnel.",
                        "interior_exterior": "interior",
                        "layout": "Concrete bore.",
                        "light": "Low strip light",
                        "time_of_day": "daytime",
                        "cast": ["gladias"],
                        "props": [{"name": "poster", "state": "taped to wall"}],
                        "palette": "Grey concrete",
                        "invented": [],
                    }
                ]
            }
        )
    )
    plates = tmp_path / "plates.yaml"
    plates.write_text(
        yaml.safe_dump(
            {
                "plates": [
                    {
                        "id": "p1",
                        "source_unit_n": 1,
                        "scene": "sc_t",
                        "anchor": True,
                        "stages_phrase": "He walked into the tunnel.",
                        "still_path": "stills/p1.png",
                        "reference_images": [],
                        "prompt": "Wide shot of tunnel.",
                    },
                    {
                        "id": "p2",
                        "source_unit_n": 2,
                        "scene": "sc_t",
                        "anchor": False,
                        "derived_from": "p1",
                        "derivation": "ots",
                        "subject": "poster",
                        "stages_phrase": "He looked at the poster.",
                        "still_path": "stills/p2.png",
                        "reference_images": ["stills/p1.png"],
                        "prompt": "Over the shoulder at the poster.",
                    },
                ]
            }
        )
    )
    errs, _ = vpd.check(plates, locks, only_ids=None, require_stills=False)
    assert any("single-person scene" in e for e in errs)

