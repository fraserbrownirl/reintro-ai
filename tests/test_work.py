"""A workbook is a script that is not Accelerando, on the same rail."""

from __future__ import annotations

from pathlib import Path

import pytest

import chapter_status
from accelerando5.segment import segment_document
from flatten_html_chapter import flatten_html
from workroot import REPO, resolve_work

FIXTURE = """
<div class="document-page">
<nav class="chapter-nav">skip me</nav>
<h1>Chapter 1</h1>
<div class="dateline"><span class="place">Place</span><span class="sep">·</span><span class="date">Year 1</span></div>
<p>A person walked in. <span style="color:red">"Hello!"</span>, they said.</p>
<div class="device-view"><table>
<tr><th>Vote on: Somewhere</th></tr>
<tr><td>Summary here.</td></tr>
</table></div>
<blockquote>LOUD LINE<p>SECOND LINE</p></blockquote>
<svg><path d="M 1 2"/><text>Score</text></svg>
</div>
"""


def test_accelerando_is_the_repo_root():
    work = resolve_work("accelerando")
    assert work.root == REPO
    assert work.flag == ""


def test_unknown_work_is_refused():
    with pytest.raises(SystemExit):
        resolve_work("no-such-workbook")


def test_workbook_commands_do_not_land_in_accelerando():
    ch = chapter_status.Chapter(1, "snowmoon1")
    assert ch.work.root == REPO / "works" / "snowmoon1"
    assert ch.display("movie/ch{NN}_buckets_v1.yaml") == (
        "works/snowmoon1/movie/ch01_buckets_v1.yaml"
    )
    cmd = ch.expand_command(
        "python3 scripts/segment_chapter.py --chapter {N}{WORK}"
    )
    assert cmd == "python3 scripts/segment_chapter.py --chapter 1 --work snowmoon1"
    gate = ch.expand_command(
        "python3 scripts/bucket_fidelity_check.py movie/ch{NN}_buckets_v1.yaml"
    )
    assert gate.endswith("works/snowmoon1/movie/ch01_buckets_v1.yaml")
    assert "--work" not in gate


def test_accelerando_commands_stay_unprefixed():
    ch = chapter_status.Chapter(4)
    assert (
        ch.expand_command("python3 scripts/segment_chapter.py --chapter {N}{WORK}")
        == "python3 scripts/segment_chapter.py --chapter 4"
    )
    assert ch.expand_command("movie/ch{NN}_master.yaml") == "movie/ch04_master.yaml"


def test_segment_document_is_the_whole_file(tmp_path: Path):
    src = tmp_path / "chapter.txt"
    src.write_text('She walked in.\n"Hello," he said.\n', encoding="utf-8")
    spans, meta = segment_document(src, 1)
    assert meta["line_start"] == 1
    assert meta["line_end"] == 2
    assert any(sp.kind == "dialog_quote" and sp.text == '"Hello,"' for sp in spans)


def test_flatten_keeps_screen_words_and_drops_chrome():
    text = flatten_html(FIXTURE)
    assert "skip me" not in text
    assert "Chapter 1" not in text
    assert "M 1 2" not in text
    assert "Place · Year 1" in text
    assert '"Hello!"' in text
    assert "Vote on: Somewhere" in text
    assert "Summary here." in text
    assert "LOUD LINE" in text
    assert "SECOND LINE" in text
    assert "Score" in text
