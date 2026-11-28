"""Recreate data/musique/sample_100.json: 100 answerable MuSiQue validation
questions, taken as 13 consecutive questions at each of 8 evenly spaced
offsets (0, 300, ... 2100) so two-, three- and four-step questions are all
represented, then cut to the first 100. The committed file is the source of
truth; this documents how it was made.

MuSiQue (Trivedi et al., TACL 2022) is released under CC BY 4.0. This reads
the copy at https://huggingface.co/datasets/bdsaglam/musique ("answerable"
configuration, validation split) through the Hugging Face datasets-server API.

    python harness/musique/fetch_sample.py
"""
import json
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "data" / "musique" / "sample_100.json"
API = ("https://datasets-server.huggingface.co/rows?dataset=bdsaglam/musique"
       "&config=answerable&split=validation&offset={offset}&length=13")


def main():
    rows = []
    for offset in range(0, 2101, 300):
        with urllib.request.urlopen(API.format(offset=offset), timeout=60) as r:
            rows += [x["row"] for x in json.load(r)["rows"]]
    rows = rows[:100]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {len(rows)} questions to {OUT}")


if __name__ == "__main__":
    main()
