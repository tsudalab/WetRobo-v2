# find_api: how well it finds things, and what was tried instead

`find_api` (hub tool; `python3 hub/apis.py <words>`) searches one index of everything callable here: the hub's
tools and modules, every unit under `api/`, members' work in progress, methods and promotions. It ranks by word
matching (field-weighted, with a synonym table) and returns the top entries with their summaries; the agent
reads them and chooses. The "this already exists" hook (`hub/dup_hook.py`) runs the same search on a script
that is about to be written.

On 2026-12-02 the operator asked whether this is the right design, or whether something like RAG would be
better. This page is the measurement made that day.

## The questions

70 questions with the entries that count as right (`admin/find_api_eval/questions.json` holds all but the
Japanese ones; `python3 admin/find_api_eval/run.py` re-scores the word matching):

| set | n | what |
|---|---|---|
| English | 36 | requests a member would type: "open the screw cap of a 50 mL tube standing in the rack" |
| Japanese | 15 | the same requests as a Japanese speaker would type them |
| long tail | 10 | jobs of units that no entry page lists under "Start here" |
| hook | 3 | the docstrings of three scripts that rewrote existing units on 2026-12-02 |
| nothing exists | 6 | jobs no unit does: count colonies, pipette, pour, read a barcode, weigh, open the incubator |

Caveat: the questions were written by the operator's session after it had read the entry pages. They favour
the words those pages use, and so they favour word matching with the pages and the catalog below.

## Search alone

Share of questions with a right entry first / in the top five. "Nothing exists" is the AUC of the top score
between questions with an answer and questions without (1.0: the score alone tells them apart).

| ranking | English | Japanese | long tail | hook | nothing exists |
|---|---|---|---|---|---|
| word matching, before the entry pages | 0.36 / 0.67 | 0.33 / 0.47 | 0.20 / 0.30 | 1.00 / 1.00 | 0.89 |
| word matching, with the entry pages (now) | 0.64 / 0.83 | 0.47 / 0.67 | 0.70 / 0.90 | 1.00 / 1.00 | 0.92 |
| word matching, no Japanese synonyms | 0.64 / 0.83 | 0.07 / 0.20 | 0.70 / 0.90 | 1.00 / 1.00 | 0.92 |
| embeddings, multilingual MiniLM-L12 | 0.44 / 0.72 | 0.40 / 0.60 | 0.30 / 0.30 | 0.67 / 0.67 | 0.92 |
| embeddings, embeddinggemma-300m | 0.56 / 0.81 | 0.47 / 0.73 | 0.70 / 0.90 | 1.00 / 1.00 | 0.98 |
| words + embeddinggemma (rank fusion) | 0.58 / 0.86 | 0.47 / 0.87 | 0.90 / 1.00 | 1.00 / 1.00 | 0.98 |

The embeddings ran on the CPU with `fastembed` (ONNX) over the 1,018 entries that search can return; the
embeddinggemma model is 1.2 GB and takes about 160 ms per query here.

## With an LLM choosing

The agent that calls find_api is itself a language model, so the realistic measure is whether it ends up at the
right entry. A small model (Claude Haiku) was given each question with either the search's top ten or a one-page
catalog (every "Start here" row of the entry pages, the hub's tools and modules with one line each; about 7,500
tokens), and asked for the one entry to use, or none. Right answers:

| what the model saw | English | Japanese | long tail | hook | nothing exists |
|---|---|---|---|---|---|
| the catalog only | 34/36 | 14/15 | 0/10 | 2/3 | 6/6 |
| word matching's top ten | 28/36 | 11/15 | 9/10 | 3/3 | 5/6 |
| fused (words + embeddings) top ten | 22/36 | 9/15 | 10/10 | 2/3 | 5/6 |

Some misses are only the name written differently ("Arm.recover_joint_bounds" for the tool
`recover_joint_bounds`). The two English misses of the catalog were jobs done by methods of `hub/motion.py`
(fold the arm, squeeze harder), which the catalog listed only as a module. On the long tail the catalog gave a
confident wrong unit six times out of ten instead of "none".

## What it says

1. **The vocabulary was the problem, not the ranking method.** The units describe themselves in the words of the
   sessions that made them; the entry pages, which say in plain words what each unit is for, nearly doubled
   first-place answers (0.36 to 0.64). Embeddings did not beat that for English, helped a little for Japanese,
   the long tail and "nothing exists", and would add a 1.2 GB model, a dependency and re-embedding on every change.
   Not adopted for now.
2. **Query in English.** The same request in English found the right entry first 64% of the time, in Japanese
   with the synonym table 47%. The agents translate for free; the tool description now asks for English and the
   Japanese synonyms are gone (the repository is English, operator 2026-12-02).
3. **An LLM reading a short catalog is the best answer for common jobs and a bad one for rare jobs.** It knows
   when nothing in the catalog fits, but not that the catalog is incomplete. The two belong together: the catalog
   for the common case, the search for the rest, and never "nothing exists" from the catalog alone.
4. **The largest unknown is use.** Until 2026-12-02 no call was recorded. In the operator's 32 Codex sessions on
   this machine find_api was called twice, both in that day's test; in its Claude Code sessions, never. Members'
   sessions run in their own accounts and are not visible. Every call now goes to `state/find_api.jsonl` (member,
   query, the names returned): re-run this evaluation on those queries when there are enough of them.

## Not done yet

- Putting the catalog (the "Start here" rows, the main `hub.motion.Arm` methods, the hub's tools) into every
  agent's instructions, with the rule in 3. It adds about 5,000-7,500 tokens to every session.
- Embeddings: worth another look if the logged queries show misses that a plain-words entry page does not fix.
