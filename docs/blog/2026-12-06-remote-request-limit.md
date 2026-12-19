---
title: "Every remote request now has a size limit and a log line"
authors: [carefree]
tags: [fix, tooling, fleet]
---

A remote endpoint with no `max_context` used to have no size limit at all. That
included the built-in `nvidia-build` endpoint. An oversized prompt was sent
anyway, and a long, non-streamed reply could sit silent until the 600-second
read timeout. Nothing recorded how big the request was, so a timeout could not
be tied to its size afterwards.

<!-- truncate -->

**A limit on every remote request.** Before `Endpoint.chat` sends anything, it
checks the estimated prompt plus the reply budget against the endpoint's
`max_context`. A remote endpoint that declares none is held to 32,768 tokens.
That number is deliberately conservative; it was not taken from a model card. If
the request is over, the reply budget is cut to the room left. If less than
1,024 tokens (or the endpoint's `min_completion_tokens`) would be left, the
request is not sent and the result is
`failed-budget`, which is never counted as a model failure or a timeout. A local
endpoint without a `max_context` is still unchecked, because you run it and know
its size.

**Trimming before refusing.** When an executor prompt is over the limit,
`anchor work` trims it in a fixed order before giving up:

1. the retry history
2. files, largest first: the step's own files, then context files
3. the plan outside the current step

The task itself is never trimmed. A plan over 24,000 characters is always sent
as its header, headings, Goal and the current step. Each attempt's transcript
header names what was trimmed.

**A log line per request.** Each call appends one JSON line to
`var/fleet-metrics/requests.jsonl`. The line records:

- the endpoint
- prompt characters and estimated tokens
- the reply budget and the limit
- elapsed seconds, and the status of each HTTP attempt when it was retried
- the outcome: `ok`, `empty`, `timeout`, `http-<code>`, `transport`, `error` or `failed-budget`

Use `ANCHOR_REQUEST_LOG` to move the file and `ANCHOR_NO_REQUEST_LOG=1` to turn
it off. Transcript headers carry the same figures, including for attempts that
timed out.

**Streaming.** A new `stream: true` endpoint quirk streams the reply, so a long
generation keeps the connection busy instead of going silent. The call's timeout
still bounds the whole reply. `nvidia-build` now streams.

**What to check:** if one of your remote rows in
`~/.config/anchor/endpoints.local.yaml` has no `max_context`, it is now held to
32,768 tokens. Declare its real context to lift that.
