# AnswerCheck: design

## Why
Teams change a prompt or a model, run some tests, see a higher number and ship. The number usually comes
from a second model marking the first one, and nobody has checked the marker. AnswerCheck answers one
question: **is this version really better, and how sure are we?**

## What it does
1. Sends a fixed set of questions to a chatbot over HTTP.
2. Checks each answer with plain rules (required and forbidden words) and with a judge model that tests every
   claim against the passages the chatbot was given.
3. Lets a person mark answers right or wrong without seeing the judge's verdict.
4. Uses those marks to measure the judge and turn its raw pass rate into a score with a range.
5. Compares two versions question by question and says better, worse or too close to call.

## Approaches considered
| Approach | Trade-off |
|---|---|
| Configure an existing tool (promptfoo, DeepEval, Ragas) | Quickest, but checking the judge is left to you |
| **Small tool built around trust in the score** (chosen) | Fewer features, but the check on the judge is the main thing it does |
| Hosted platform with accounts and dashboards | Large, and Langfuse already does it well |

## Decisions
- **No runtime dependencies.** Python's standard library covers HTTP, TOML and the marking page.
- **Any judge with an OpenAI-style API.** The default is a local llama.cpp server, so a run costs nothing.
- **Three outcomes, never two.** An answer the judge could not mark, or a request that failed, is reported as
  such. It is never counted as wrong or quietly dropped.
- **A person's mark beats the judge.** Marked answers count directly; the judge only speaks for the rest.
- **Denials are checked in reverse.** "It does not use X" stands unless a passage says the opposite, because
  passages rarely say what is not so.
- **Comparisons treat both versions alike.** A person's marks decide a question only when both versions' answers
  were marked. Correcting the judge on one side only would tilt the result.
- **Critical questions use rules only,** so a mood swing in the judge cannot block a release.

## Not included
Live monitoring. It means storing visitors' questions, which needs a privacy notice first.
