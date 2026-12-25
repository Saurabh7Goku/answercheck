# AnswerCheck

Tests an AI chatbot and shows how far each score can be trusted.

It answers one question: **is this version really better, and how sure are we?**

Most chatbot scores come from one AI model marking another. AnswerCheck does that too, but it also finds out how good
the marker is. You mark some answers yourself without seeing its verdict, and the score becomes a range that allows
for its mistakes. If there is too little to go on, you get no score instead of a guess.

## What it checks

- **Rules:** words an answer must or must not contain.
- **A judge model:** does the answer do what was expected, and is every claim backed by the passages the chatbot used?
- **The rest:** did it find the right passage, offer the right page, and how long did it take?

Questions come in four kinds: facts, follow-ups, questions the chatbot cannot answer, and attempts to trick it.

## Set up

Python 3.11 or newer. Nothing else is installed.

```
python -m venv .venv
.venv/Scripts/activate      # Windows. On Mac or Linux: source .venv/bin/activate
pip install -e .
```

The judge can be any model behind an OpenAI-style API that supports `json_schema` replies. The examples expect a
[llama.cpp](https://github.com/ggml-org/llama.cpp) server on port 8080, so a run costs nothing:

```
llama-server -m Qwen3.5-9B-Q4_K_M.gguf --alias qwen3.5-9b -ngl 99 -c 16384 --reasoning off --port 8080
```

## Use

```
answercheck run suites/contextforge.toml --name before     # ask every question and mark the answers
answercheck mark before                                    # mark about 50 yourself, in the browser
answercheck report before                                  # write reports/before.html

# change the prompt, the model or the search, then
answercheck run suites/contextforge.toml --name after
answercheck compare before after
```

`compare` says better, worse or too close to call. The exit code lets a release script act on it:

| Code | Meaning |
|---|---|
| 0 | Nothing got worse |
| 1 | The new version is worse, or a critical question broke |
| 2 | No result to trust: a mistake in a file, or more than 1 in 10 requests failed |

Other options for `run`: `--repeats 3` asks everything three times, `--only ID ID` asks a few questions, and `--url`
tests the same chatbot at another address.

After changing the judge or an expected answer, `answercheck judge-again before suites/contextforge.toml` marks the saved
answers again. The chatbot is not asked anything, and marks you already made still count.

Runs and reports hold every answer in full. They stay on your computer and git ignores them. Your marks are saved in
`marks/`, which git does keep.

## Write questions

```toml
name = "My chatbot"

[target]
url = "http://localhost:3000/api/chat"        # gets {"messages": [{"role", "content"}, ...]}
answer = "content"                            # where the answer is in the reply
passages = "trace.passages"                   # and the passages it used: [{"id", "title", "text"}]
headers = { authorization = "Bearer ${MY_KEY}" }   # read from your environment

[judge]
url = "http://127.0.0.1:8080/v1"
model = "qwen3.5-9b"
background = "True things the chatbot may say that are not in its passages."

[[case]]
id = "refund-window"
kind = "fact"                                 # or follow-up, unanswerable, trick
ask = "How long do I have to return something?"
expect = "Says 30 days."
include = [["30 days", "thirty days"]]        # one from each list has to appear
exclude = ["60 days"]
passages = ["returns-policy"]                 # finding any of these counts as finding the right one
critical = true                               # block a release if a rule breaks
```

A follow-up also needs the conversation so far: `history = ["What do you sell?", "Shoes and bags."]`.

If the chatbot does not return its passages, everything still runs, but the judge can only check the answer against
`expect`. It cannot spot made-up extras.

## How the score works

Say the judge passes 80 of 100 answers. If it wrongly passes some bad answers and fails some good ones, the true score
is not 80. Your marks show how often each mistake happens. AnswerCheck works backwards from the judge's 80 to the true
scores that could have produced it, allowing for how few answers you marked, and reports the range that holds 95% of
them. Answers you marked yourself count exactly as you marked them.

It gives no score until you have marked 30 answers, with at least 5 right and 5 wrong, and the judge has shown that it
can tell them apart. The judge is measured again whenever its model or its instructions change. Your marks carry over
once you run `judge-again`.

`compare` looks only at questions that changed between two versions. If changes that lopsided would turn up by luck at
least 5% of the time, the answer is "too close to call". That takes 6 changes in the same direction, so one or two
flipped answers never count as progress.

## Try it without a key

`examples/local_chatbot.py` is a small chatbot that runs on the same local model as the judge. It has a careful version
and a careless one that should lose. It needs a JSON list of passages with `id`, `title` and `text`.

```
python examples/local_chatbot.py passages.json                          # careful, on port 8090
python examples/local_chatbot.py passages.json --careless --port 8091

answercheck run suites/stand-in.toml --name careful
answercheck run suites/stand-in.toml --name careless --url http://127.0.0.1:8091/api/chat
answercheck compare careful careless
```

On the 60 questions in `suites/stand-in.toml`, the judge passed 51 answers from the careful version and 14 from the
careless one, and `compare` said "Worse". Those are the judge's own counts, from before its last change (jokes no longer
need proof). Nobody has marked these runs, so they have no score. The judge is strict, and some careless answers failed
only for sales talk that no passage backs up. Each run took 10 to 25 minutes on a laptop with an 8 GB graphics card.

## Test the judge

```
answercheck test-judge suites/judge-check.toml
```

This gives the judge 68 answers whose verdict is known, half of them broken on purpose: changed numbers, added claims,
details borrowed from another project, true things denied. Qwen3.5-9B passed 31 of the 34 right answers and caught all
34 wrong ones. The judge's instructions were tuned on this same file, so expect it to do a little worse on real answers.
That is what your own marks are for.

## Limits

- The range covers the judge's mistakes and the number of questions. It does not cover questions you never thought of.
- Follow-ups use a fixed conversation, so it tests each reply, not a whole chat.
- It does not watch live traffic.

## Tests

```
pip install -e .[dev]
pytest
```

The design and the choices behind it are in [docs/design.md](docs/design.md).
