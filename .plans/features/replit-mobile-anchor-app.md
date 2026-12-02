# Plan: Replit-built mobile app that runs a model under Anchor discipline

<!-- Private draft (*.local.md). Path under drafts/ = not ready for /work.
     Promote via /draft --promote when scoped. -->

- **Value:** medium
- **Priority:** P3
- **Slug:** replit-mobile-anchor-app
- **Preferred models:** human
- **Assignee:** human
- **Depends on:** none

## Progress
- [ ] Step 0: Pick the architecture (blocks everything else)
- [ ] Step 1: Replit project + Anchor checkout on the server side
- [ ] Step 2: Model endpoint reachable from the Replit app
- [ ] Step 3: Anchor-disciplined turn (system prompt + format gate) server-side
- [ ] Step 4: Expo client that talks to the deployment
- [ ] Step 5: Run it on a real handset (Expo Go)
- [ ] Step 6: Auth + secrets before it leaves your LAN
- [ ] Step 7: Decide whether to submit to a store
- [ ] Done when holds

## Goal

**You (the operator)** stand up a Replit-built mobile app on your own Android phone or iPhone that answers prompts through a model **governed by Anchor's discipline** — task spec in, structured verified output back — rather than a raw chat completion.

## Why this exists

Anchor's doctrine is where the value is: one task per context, self-contained specs, forced output format, verification before "done". None of that is tied to a desktop. A phone client is a legitimate front end for it — a way to hand a plan to your own fleet from wherever you are.

This is an **exploration**, deliberately filed P3: it is not core repo work and does not block anything. It is human-assigned because the Replit build, the device pairing, and any store submission all require a person's account, hardware, and judgment.

## The architecture decision (Step 0 — do this first)

**"Run a model with an Anchor dependency, on Android or iPhone" cannot be literal.** Anchor is Python (`scripts/anchor_client.py`, `orchestrate.py`, the doctrine markdown); Replit's mobile stack is **React Native + Expo** (verified 2026-08-18 — Replit's mobile builder generates RN/Expo apps and offers a guided App Store path; native builds require the desktop web workflow, though web apps can be built and deployed from the phone). Python does not run on the handset. So decide which half lives where:

| Path | Model runs | Anchor runs | Phone is |
|------|-----------|-------------|----------|
| **A — Replit backend + thin client (recommended)** | Behind an OpenAI-compatible endpoint the Replit deployment can reach | **Unchanged Python** on the Replit deployment | An Expo client over HTTPS |
| **B — On-device model, doctrine ported** | On the handset (llama.cpp binding / MLC / platform on-device APIs) | **Not the package** — system prompts + format gates ported to TS | The whole product |
| **C — Hybrid** | Small model on-device for cheap turns; bigger endpoint for planned work | Python server-side for the planned path only | Both |

**Recommend A.** It keeps `anchor_client.py`'s quirks handling, the mythos-core system prompt, and the output-format gate as *the shipped implementations* rather than a second copy that will drift — the same reasoning that keeps model quirks out of callers everywhere else in this repo. B is a real product but it is a **port**, and should be scoped as one, honestly, rather than described as "Anchor on mobile".

Whichever path: an offline phone with no reachable endpoint gets **no** model. Say that out loud before building.

## Constraints

- **Your accounts, your spend.** A Replit deployment that stays up costs money; a hosted model endpoint costs per token. Decide the budget before step 2, not after a surprise bill.
- **Secrets never in the repo.** API keys go in Replit's secrets store, read from the environment — the same rule Anchor applies to `ANCHOR_API_KEY` / broker credentials.
- **Do not expose an unauthenticated endpoint.** A public URL that proxies a model is an open relay for anyone who finds it. Auth before it leaves your LAN (step 6) is not optional.
- **CPU-only server tiers cannot serve a large model.** If the model is to run *on* Replit rather than behind an endpoint, expect a small quantized model and slow tokens — verify before designing around it.
- Anchor side: Python 3.10+, OpenAI-compatible endpoints only, quirks stay in `anchor_client.py`.
- This plan produces a **personal app**, not a repo feature. Nothing here changes Anchor's shipped surface, and nothing about it belongs in Anchor's public docs unless it later ships as one.

## Steps

| # | Task | Touches | Verify by | Route to |
|---|------|---------|-----------|----------|
| 0 | **Decide the path** (A / B / C above) and write the choice plus the reason into this plan. Everything downstream depends on it; the steps below assume **A** | this plan | the choice is written down | human |
| 1 | Create the Replit project; get the Anchor checkout (or just `scripts/anchor_client.py` + `anchor/system-prompts/mythos-core.md`) onto the server side; confirm `python3 -c "import anchor_client"` runs there | Replit project | import succeeds in the Replit shell | human |
| 2 | Make a model reachable: either point at an existing OpenAI-compatible endpoint (your own box over a tunnel, or a hosted one) **or** serve a small quantized model on the deployment. Register it in an `endpoints.yaml` the deployment reads; keep the key in Replit secrets | `endpoints.yaml`, Replit secrets | a one-line `Fleet(...).pick("executor").chat([...])` returns text | human |
| 3 | Wrap one **Anchor-disciplined turn** server-side: mythos-core as the system prompt, the caller's text as a self-contained task spec, and the response checked with `has_required_footer` before it is returned. A reply missing `## Result` / `## How to verify` comes back as a format failure, not as an answer | small HTTP handler on Replit | POST a spec → structured reply; POST something vague → an honest format failure rather than a confident guess | human |
| 4 | Build the Expo client: one screen, a text box, a send button, the structured reply rendered. Point it at the deployment URL | Replit mobile project | runs in the simulator/preview | human |
| 5 | **Run it on your actual handset** via Expo Go — this is the step that makes it real, and the one most likely to surface CORS, HTTPS, and timeout problems | phone + deployment | a real prompt answered on the phone, over the network, not on a simulator | human |
| 6 | Auth + hardening before the URL is shared or the app leaves the LAN: a bearer token the client sends and the server requires, request size and rate limits, and no model key ever reaching the client | Replit deployment | an unauthenticated request is refused; the client bundle contains no API key | human |
| 7 | Decide whether this stays personal (Expo Go / internal distribution) or goes to a store. If a store: expect review scrutiny of AI-generated content and account/data handling — budget time for it, and confirm the current submission flow at that moment rather than trusting this plan's snapshot | — | a decision, written down | human |

## Risks

| Risk | Mitigation |
|------|------------|
| "Anchor on the phone" turns out to mean a TS port nobody scoped | Step 0 forces the choice before any building |
| Open proxy on a public URL | Step 6 is a gate, not a nicety; do not skip it because "nobody knows the URL" |
| Runaway spend (always-on deployment + per-token model) | Set the budget in the Constraints before step 2; prefer an endpoint you already run |
| Model too large for the server tier | Verify tokens/sec on the real tier at step 2, before building a UI around it |
| Vendor snapshot goes stale — Replit's mobile flow, tiers, and store path all move | Every vendor specific here is dated 2026-08-18 `(unverified at execution)`; re-check at step 0 and step 7 |
| A pretty client that returns unverified answers | Step 3's format gate is the whole point — a phone client with no verification is just a chat app |

## Escalation triggers

- Choosing **B** (on-device) → re-scope as a port with its own plan; do not run it under this one
- Wanting the app to drive real `.plans/` work (claim/execute) rather than single turns → separate plan; that is a remote-control surface for the fleet and needs its own auth model
- Any store submission question → human/legal judgment, not a coding decision

## Done when

- [ ] The architecture choice is written down with its reason
- [ ] A prompt typed on your phone reaches the model and comes back **through** the Anchor path (system prompt applied, footer checked), not a raw completion
- [ ] A deliberately vague prompt produces an honest refusal or format failure rather than a confident guess
- [ ] No API key exists in the client bundle or the repo; the endpoint refuses unauthenticated requests
- [ ] The running cost is known and accepted
- [ ] The store-or-not decision is recorded

## Out of scope

- Making this an Anchor product feature or documenting it in Anchor's public docs
- Driving the `.plans/` lifecycle from the phone (separate plan, separate auth model)
- Porting Anchor's Python to TypeScript
- Offline on-device inference under path A

## Open questions

1. Path A, B, or C? (Step 0.)
2. Which model, and served where — your own box over a tunnel, a hosted endpoint, or on the Replit tier?
3. Personal app only, or store submission?
4. Single-turn assistant, or eventually a client for the fleet?

### Suggested defaults

| Q | Default |
|---|---------|
| 1 | **A** — keeps Anchor's Python as the one implementation; revisit B only if offline use is a hard requirement |
| 2 | An endpoint you already run, reached over a tunnel — cheapest, and the model is one you already trust |
| 3 | Personal (Expo Go) until step 3's gate demonstrably works |
| 4 | Single-turn first; the fleet client is a separate plan |
