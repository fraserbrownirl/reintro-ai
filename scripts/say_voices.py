"""Assign macOS `say` voices from config/say_voices.yaml.

The agent judges say_role from the text. This module picks the voice. A human
role never falls through to a compact or eloquence voice: if nothing on the
preference list is installed, the result is the name to download.
"""

from __future__ import annotations

import re
import subprocess
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "config" / "say_voices.yaml"

# Narration is most of the listen, so it is seated before anyone else.
# Everyone else keeps the order the cast file was written in, which is how
# the protagonist is seated ahead of a one-line speaker.
_ROLE_FIRST = "narrator"

_LANG_CODE = re.compile(r"^(.*?)\s+[a-z]{2}[_-][A-Za-z0-9]+\s*$")


@lru_cache(maxsize=1)
def load_catalog(path: str = str(CATALOG_PATH)) -> dict:
    data = yaml.safe_load(Path(path).read_text()) or {}
    data["by_name"] = {v["name"]: v for v in data.get("voices") or []}
    return data


def language_of(voice: str) -> str | None:
    rec = load_catalog()["by_name"].get(voice)
    if not rec:
        return None
    return rec.get("language")


def parse_say_list(text: str) -> set[str]:
    """Names from `say -v '?'`. The language code is the column after the name."""
    names: set[str] = set()
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        match = _LANG_CODE.match(line)
        names.add(match.group(1).strip() if match else line)
    return names


def installed_names() -> set[str]:
    try:
        out = subprocess.run(
            ["say", "-v", "?"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise RuntimeError(f"could not run say: {exc}") from exc
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or "say -v '?' failed")
    return parse_say_list(out.stdout)


def read_installed_file(path: Path) -> set[str]:
    names = set()
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            names.add(line)
    return names


def _is_say(cast: dict, entry: dict) -> bool:
    model = entry.get("model") or cast.get("default_model") or cast.get("provider")
    return model == "macos_say"


# A person is Premium or Enhanced. Compact, eloquence, and novelty are not
# a human voice, including after the list has been used once.
_HUMAN_ROLES = {
    "narrator",
    "adult_female",
    "adult_male",
    "teen_male",
    "child_female",
    "child_male",
}
_LEGAL_TIERS = {"premium", "enhanced"}
_DOWNLOAD = "Accessibility → Read & Speak → System voice"


def _preference(role: str, language: str, catalog: dict) -> list[str]:
    spec = catalog["roles"][role]
    by = spec.get("by_language") or {}
    if language in by:
        return list(by[language])
    return list(spec.get("preference") or [])


def _order(voices: dict) -> list[tuple[str, dict]]:
    items = list(voices.items())
    first = [(n, v) for n, v in items if v.get("say_role") == _ROLE_FIRST]
    rest = [(n, v) for n, v in items if v.get("say_role") != _ROLE_FIRST]
    return first + rest


def _legal_human_voice(voice: str, catalog: dict) -> bool:
    rec = (catalog.get("by_name") or {}).get(voice) or {}
    return rec.get("tier") in _LEGAL_TIERS


def _holders(seated: dict[str, str]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for name, voice in seated.items():
        out.setdefault(voice, set()).add(name)
    return out


def _partners(entry: dict) -> set[str]:
    return {str(n) for n in (entry.get("shares_scene_with") or [])}


def _download(name: str, role: str, missing: str, pref: list[str]) -> str:
    return (
        f"{name}: no speakable {role} voice installed. "
        f"Download {missing} ({_DOWNLOAD}). "
        f"Preference: {', '.join(pref)}."
    )


def _reuse_voice(
    pref: list[str],
    installed: set[str],
    seated: dict[str, str],
    roles: dict[str, str],
    entry: dict,
    role: str,
    catalog: dict,
) -> str | None:
    """A Premium or Enhanced voice not held by someone in this speaker's scenes.

    A second person of the same role gets a different voice while one remains.
    """
    holders = _holders(seated)
    partners = _partners(entry)
    same_role = {voice for who, voice in seated.items() if roles.get(who) == role}
    ranked = []
    for index, voice in enumerate(pref):
        if voice not in installed or not _legal_human_voice(voice, catalog):
            continue
        if holders.get(voice, set()) & partners:
            continue
        ranked.append((voice in same_role, len(holders.get(voice, set())), index, voice))
    if not ranked:
        return None
    ranked.sort()
    return ranked[0][3]


def _seat(
    name: str,
    entry: dict,
    installed: set[str],
    seated: dict[str, str],
    roles: dict[str, str],
    catalog: dict,
) -> tuple[str | None, str | None, bool]:
    """Return (voice, error, reused). A voice is seated only when there is no error."""
    role_names = catalog.get("roles") or {}
    role = entry.get("say_role")
    if not role:
        return None, (
            f"{name}: macos_say speaker has no say_role. "
            f"Judge one of {', '.join(role_names)} from the text, then "
            f"run assign_say_voices.py --write."
        ), False
    if role not in role_names:
        return None, f"{name}: unknown say_role {role!r}", False
    spec = role_names[role]
    language = str(entry.get("say_language") or "American")
    if language != "American" and language not in (spec.get("by_language") or {}):
        return None, (
            f"{name}: no {language} preference for {role} in config/say_voices.yaml. "
            f"Add an Enhanced or Premium voice for that language."
        ), False
    pref = _preference(role, language, catalog)
    used = set(seated.values())
    human = role in _HUMAN_ROLES
    if human:
        free = [
            v for v in pref
            if v not in used and v in installed and _legal_human_voice(v, catalog)
        ]
    else:
        free = [v for v in pref if v not in used and v in installed]
    if free:
        return free[0], None, False
    if human:
        labeled = entry.get("say_voice") or entry.get("voice") or ""
        if (
            entry.get("voice_reused")
            and labeled in pref
            and labeled in installed
            and _legal_human_voice(labeled, catalog)
            and not (_holders(seated).get(labeled, set()) & _partners(entry))
        ):
            return labeled, None, True
        pick = _reuse_voice(pref, installed, seated, roles, entry, role, catalog)
        if pick is not None:
            return pick, None, True
        missing = [v for v in pref if v not in installed]
        if missing:
            return None, _download(name, role, missing[0], pref), False
        return None, (
            f"{name}: {role} pool exhausted ({', '.join(pref)}). "
            f"Every remaining voice shares a scene with this speaker."
        ), False
    missing = [v for v in pref if v not in installed and v not in used]
    if missing:
        return None, _download(name, role, missing[0], pref), False
    return None, (
        f"{name}: {role} pool exhausted ({', '.join(pref)})."
    ), False


def plan(
    cast: dict, installed: set[str], catalog: dict | None = None
) -> tuple[dict[str, str], list[str], dict[str, str]]:
    """Seat every macOS speaker.

    The third map is the speakers who are reusing a voice. A human reuse is
    legal only once the cast labels it voice_reused.
    """
    catalog = catalog or load_catalog()
    planned: dict[str, str] = {}
    errors: list[str] = []
    reused: dict[str, str] = {}
    seated: dict[str, str] = {}
    roles: dict[str, str] = {}
    for name, entry in _order(cast.get("voices") or {}):
        if not isinstance(entry, dict) or not _is_say(cast, entry):
            continue
        pick, err, again = _seat(name, entry, installed, seated, roles, catalog)
        if err:
            errors.append(err)
            continue
        assert pick is not None
        planned[name] = pick
        seated[name] = pick
        roles[name] = str(entry.get("say_role") or "")
        if again:
            reused[name] = pick
    return planned, errors, reused


def assignment_errors(cast: dict, installed: set[str], catalog: dict | None = None) -> list[str]:
    """Empty when the cast already holds the voice plan() would write."""
    catalog = catalog or load_catalog()
    planned, errors, reused = plan(cast, installed, catalog)
    voices = cast.get("voices") or {}
    for name, pick in planned.items():
        entry = voices[name]
        got = entry.get("say_voice") or entry.get("voice") or ""
        role = entry.get("say_role")
        if name in reused and not entry.get("voice_reused"):
            errors.append(
                f"{name}: say_voice is {got or '(unset)'}; "
                f"reuse {pick} for {role} and set voice_reused. "
                f"Do not use a compact or eloquence voice."
            )
            continue
        if got != pick:
            errors.append(
                f"{name}: say_voice is {got or '(unset)'}; catalog assigns {pick} for {role}."
            )
    return errors
