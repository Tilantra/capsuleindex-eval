# MuSiQue sample

`sample_100.json` holds 100 answerable questions from the MuSiQue validation set, each with
its 20 paragraphs (the ones it needs, marked `is_supporting`, and MuSiQue's own distractors):
48 two-step, 39 three-step and 13 four-step questions, 1,199 distinct paragraphs in all.
`harness/musique/fetch_sample.py` shows how it was taken.

MuSiQue: Harsh Trivedi, Niranjan Balasubramanian, Tushar Khot, Ashish Sabharwal,
"MuSiQue: Multihop Questions via Single-hop Question Composition", TACL 2022
([paper](https://arxiv.org/abs/2108.00573), [data](https://github.com/StonyBrookNLP/musique)).
Released under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); this file is an
unmodified subset, read from the copy at
[huggingface.co/datasets/bdsaglam/musique](https://huggingface.co/datasets/bdsaglam/musique).
