# reintro

A script goes in. An illustrated audiobook comes out.

The pipeline segments a text, classifies each sentence as dialog, narration, or picture-only description, harvests what can actually be photographed, and cuts those pictures onto the spoken bed. Narration is the soundtrack. Description is never spoken.

## What is in this repository

The tooling: rules, gates, scripts, and the agent skills that run them. One worked example is included, chapter 1 of [Snowmoon](https://vitalik.eth.limo/snowmoon/), under `works/snowmoon1/`. That chapter is GPL-3.0-only, which is why this repository is too.

*Accelerando* by Charles Stross is not included. The free edition is [CC BY-NC-ND 2.5](https://creativecommons.org/licenses/by-nc-nd/2.5/): no derivatives, no commercial use. The private training runs on that book stay private.

The face detector in `models/` is YuNet, MIT, copyright Shiqi Yu. See `models/LICENSE`.

## Run the example

```bash
python3 scripts/chapter_status.py --work snowmoon1 1
python3 -m pytest tests/
```

Python 3, PyYAML, and pytest. Assembly wants ffmpeg. The free voice path uses macOS `say`.

A workbook that is not the example keeps the same layout under `works/<id>/`. Accelerando paths in the docs are the shape of a run, not files shipped here.
