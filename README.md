# Minecraft Wiki RAG chatbot

[![CI](https://github.com/Amailys/minecraft-chatbot/actions/workflows/ci.yml/badge.svg)](https://github.com/Amailys/minecraft-chatbot/actions/workflows/ci.yml)

A fully local question-answering chatbot over a subset of the English [Minecraft Wiki](https://minecraft.wiki)
(tools, armor, basic blocks, some mobs; Java and Bedrock Edition). It answers only from retrieved wiki
excerpts, cites them, and says "I don't know" when the excerpts do not contain the answer.

Embeddings and generation run on [Ollama](https://ollama.com), the vector store is ChromaDB.

The repository includes a hand-graded benchmark and a list of the failures that remain.

![screenshot](docs/screenshot.png)

## Stack

| Part | Choice |
|---|---|
| Runtime | Ollama (local) |
| Embeddings | `nomic-embed-text` |
| Generation | `qwen3:8b`|
| Vector store | ChromaDB|
| Backend API | FastAPI |
| UI | Streamlit |
| Framework | None, plus a LangChain version |

The pipeline was written twice: without any framework, and with LangChain (LCEL, `core/rag_langchain.py`).
On the 40 development questions the two versions gave identical answers for 39; the 40th differs only by capital letters.

## How it works

1. **Collect** (`corpus/scope.py`, `corpus/wiki_api.py`, `corpus/build.py`): 123 pages fetched as wikitext through the MediaWiki API.
2. **Clean and split** (`corpus/sections.py`, `corpus/clean.py`, `corpus/chunker.py`): wikitext is turned into plain text, sections such as History or Trivia are dropped, and each level-2 section becomes one chunk (max 2000 characters, split further if longer). Every chunk starts with `Page > Section`. The conditions of mob drops, stored as codes in the wiki (`burn`), are translated into sentences ("only when on fire"). Result: 679 chunks.
3. **Enrich recipes** (`corpus/enrich_recipes.py`): an LLM reads ASCII crafting grids poorly, so for 69 shaped recipes, `Ingredients:` and `Layout:` lines are computed in Python and added to the chunk.
4. **Index** (`core/indexing.py`): chunks are embedded and stored in ChromaDB.
5. **Retrieve** (`core/retriever.py`): the 5 nearest chunks, after removing near-duplicates (Jaccard similarity ≥ 0.9).
6. **Generate** (`core/generation.py`): a strict system prompt (excerpts only, edition and conditions stated, citations `[n]`, fixed refusal sentence).

Other design choices worth knowing:

- **Hybrid search tested, not kept**: BM25 (keyword search) combined with dense search through Reciprocal Rank Fusion (`core/retriever.py`). It ranks the right chunk lower on both the dev and the test set (see the retrieval table below), so the final pipeline is dense only. It does find one chunk that dense search misses (Depth Strider), which is a reason to revisit it.

## Evaluation

### Method

- **Development set** (`eval/questions.jsonl`): 40 questions, 34 answerable from the corpus and 6 without an answer in it, which the chatbot must refuse to answer. Types: stat, craft, drop, behavior, Java/Bedrock edition, table, multi-page, unanswerable.
- **Test set** (`eval/questions_test.jsonl`): 20 questions, 17 answerable and 3 not (two of them near-misses, where the topic appears in other chunks but the fact does not). It was run once, on the final pipeline.
- **Grading by hand** against the wiki, one letter per answer:

| Grade | Meaning |
|---|---|
| C | Correct: every fact of the wiki answer is there, nothing false |
| I | Incomplete: nothing false, but an important fact is missing |
| M | Misleading: a false statement, or a true fact stripped of its condition (including a wrong edition) |
| A | Wrong abstention: "I don't know" although the answer is in the corpus |
| R | Correct refusal (no answer in the corpus) |
| X | Hallucination (no answer in the corpus, but the chatbot answers anyway) |

Commands: `eval-retrieval` measures retrieval alone (hit@k, MRR); `eval-generation` runs the questions and writes a CSV to grade; `eval-generation --score` prints the results table with a 95% confidence interval.

### Results

**Retrieval** (answerable questions only; a hit means a relevant chunk is among the top k; the generation was not evaluated with the hybrid retriever):

| Retriever | Set | hit@1 | hit@3 | hit@5 | MRR |
|---|---|---|---|---|---|
| Dense | dev (n=34) | 0.68 | 0.97 | 0.97 | 0.809 |
| Hybrid | dev (n=34) | 0.44 | 0.91 | 1.00 | 0.673 |
| Dense | test (n=17) | 0.71 | 0.88 | 0.94 | 0.799 |
| Hybrid | test (n=17) | 0.53 | 0.88 | 0.94 | 0.708 |

Dense search puts the relevant chunk first more often than hybrid (hit@1) on both sets. Hybrid is better only on the dev set at hit@5 (1.00 against 0.97, that is one question: Depth Strider). The one test question missed by both modes is the maximum level of Unbreaking. Each question changes hit@5 by 3 points (dev) or 6 points (test), so these differences are indicative only.

**Generation**, correct answers (C) on answerable questions:

| Version | Set | Correct | 95% CI | No false statement (C+I+A) | Correct refusals |
|---|---|---|---|---|---|
| Prompt v1 | dev (n=34) | 24 (71%) | 54–83% | 85% | 6/6 |
| + drop conditions translated into sentences | dev (n=34) | 24 (71%) | 54–83% | 85% | 6/6 |
| + prompt v2 (states edition and conditions) | dev (n=34) | 27 (79%) | 63–90% | 88% | 6/6 |
| Final pipeline, held out | **test (n=17)** | **12 (71%)** | 47–87% | 76% | 2/3 |

How to read this:

- Cleaning the drop conditions changed 4 answers but not the total. Prompt v2 gained 3 correct answers.
- With 34 and 17 questions the confidence intervals overlap widely: the data does not show that prompt v2 performs better than prompt v1, nor that the test results are poorer than the dev results.
- Test errors: 4 misleading (t01, t08, t10, t13), 1 wrong abstention (t15), 1 hallucination (t19). All comments are in `eval/results_test.csv`.

The CSV files published in `eval/` are copies of the script's outputs, renamed by version: `results_prompt1.csv`, `results_clean.csv` and `results_v2.csv` (dev set, one per version of the pipeline) and `results_test.csv` (test set). A new run writes `eval/results_qwen3_8b.csv` (dev) or `eval/results_qwen3_8b_test.csv` (test).

### Caveats on the grading

- Only one grader.
- Answers that changed after a fix were checked more closely than answers that did not change, so the comparison between versions is not perfectly consistent.

## Known limitations

- **Drop conditions that differ between editions may be absent**: the wiki stores each condition as a single code (`burn`, `player`), which `clean.py` retrieves. However, the edition-specific wording (Java or Bedrock) is generated when the page is displayed and is therefore absent from the downloaded text. As a result, the cleaning maps each code to a single sentence that does not name an edition, and edition-specific information is absent. This affects, for example, the Bedrock condition for pigs and the Java condition for spiders ("or a tamed wolf") (test t08, t10).
- **Conditions get dropped or moved**: the model sometimes states a fact without its condition, applies a condition to the wrong item, or adds a sentence that is not in the excerpts (dev q08, q10, q12; test t01, t08, t13). The prompt reduces this but does not prevent it.
- **Retrieval fails on enchantment-level tables**: "maximum level of Depth Strider / Unbreaking" is spread over dozens of equipment pages, and the right chunk is not retrieved (dev q14, test t15).
- **Near-miss questions can still trigger unsupported claims** (test t19: logs mistaken for trees).
- **No conversation memory**: each question is independent, like in the benchmark.
- **Small scope**: 123 pages. Anything outside gets a refusal, by design.
- **Answers are capped at 3 short sentences** by the prompt. For items with many conditions (e.g. mob drops that differ by edition), this may cut some of them. This is a hypothesis, not tested; a longer-answer prompt is left for a later version.

## Project structure

```
src/minecraft_chatbot/
├── config.py       # paths, URLs, model names and constants, defined in one place
├── cli.py          # the `minecraft-chatbot <command>` entry point
├── corpus/         # building the corpus: scope, wiki_api, sections, clean, chunker, enrich_recipes, build
├── core/           # embeddings, indexing, retriever (dense, BM25, hybrid, dedup), generation, rag_langchain
├── evaluation/     # retrieval (hit@k, MRR) and generation (hand-graded) benchmarks
├── api/            # FastAPI backend
└── ui/             # Streamlit frontend
Dockerfile.api      # backend image
Dockerfile.ui       # frontend image
docker-compose.yml  # runs both
eval/               # questions and graded results
data/               # generated corpus and index (not versioned)
```

## Run it

Requirements: [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com) running locally. Tested with Python 3.12 and Ollama 0.34.

```bash
ollama pull nomic-embed-text
ollama pull qwen3:8b

uv sync                       # creates .venv and installs the package with its dependencies

uv run minecraft-chatbot build-corpus
uv run minecraft-chatbot chunk
uv run minecraft-chatbot enrich
uv run minecraft-chatbot index

uv run minecraft-chatbot serve                                # terminal 1: backend API on http://localhost:8000 (docs at /docs)
uv run minecraft-chatbot app                                  # terminal 2: web interface, talks to the API
uv run minecraft-chatbot ask "How do I craft a bow?"          # or from the command line, without the API
```

The frontend reads the API address from the `API_URL` environment variable (default `http://localhost:8000`).
Direct call to the API:

```bash
curl -s localhost:8000/ask -H 'Content-Type: application/json' -d '{"question": "How do I craft a bow?"}'
```

### With Docker

Two images, one per building block (`Dockerfile.api`: FastAPI + retrieval + generation; `Dockerfile.ui`: Streamlit only).
Ollama keeps running on your machine, and `data/` is mounted into the API container instead of being copied into the image
(the corpus is CC BY-NC-SA and is not versioned).

```bash
# once, on your machine: download the corpus, chunk it, build the index (see above)
docker compose up --build         # then open http://localhost:8501
```

The API container reaches Ollama through `host.docker.internal:11434` (`OLLAMA_URL`); the UI container reaches the API through `API_URL=http://api:8000`.
To build the index from inside the container instead: `docker compose run --rm api minecraft-chatbot index`.

GitHub Actions (`.github/workflows/ci.yml`) builds both images on every push and pull request, starts the containers and checks that they answer.

Evaluation:

```bash
uv run minecraft-chatbot eval-retrieval                                               # dense retrieval, dev set (default)
uv run minecraft-chatbot eval-retrieval hybrid                                        # hybrid retrieval (BM25 + dense), dev set
uv run minecraft-chatbot eval-retrieval dense --questions=eval/questions_test.jsonl   # retrieval on the test set

uv run minecraft-chatbot eval-generation                                              # dev questions: writes the CSV to grade by hand
uv run minecraft-chatbot eval-generation --questions=eval/questions_test.jsonl        # test questions (run once, on the final pipeline)
uv run minecraft-chatbot eval-generation --engine=langchain                           # same questions with the LangChain engine
uv run minecraft-chatbot eval-generation --score eval/results_test.csv                # results table with 95% confidence interval
```

Before downloading the pages, you can set `MC_RAG_CONTACT` to your email or URL: it is sent to the wiki's servers to identify the download script.

## Data and licence

The code is released under the [MIT licence](LICENSE).

Wiki content comes from [minecraft.wiki](https://minecraft.wiki) (snapshot taken in November 2026) and is licensed under
[CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/). The downloaded pages are **not** included in
this repository; the build scripts fetch them.

The files in `eval/` contain text adapted from minecraft.wiki: questions and reference answers written from wiki pages,
and answers generated by the chatbot from wiki excerpts (cleaned, split and shortened), with comments from the author.
Changes were made to the original text. They are distributed under the same licence, CC BY-NC-SA 3.0,
with attribution to minecraft.wiki.

This project is non-commercial and is an unofficial fan project, not affiliated with Mojang or Microsoft.
