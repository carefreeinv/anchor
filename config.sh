#!/usr/bin/env bash
# config.sh — Anchor initial-config helper.
#
# Asks which platform(s), fleet tooling, default language/framework, and preferred
# model priority you want, saves the answer under ~/.config/anchor/defaults, and
# prints the exact `anchor init` / `anchor init <project-dir>` command to scaffold a project
# with those defaults. Safe to re-run any time to change your mind. The language default is
# proposed (not forced) by anchor.py's framework survey when a project's framework
# can't be detected — e.g. propose node if the project is blank and you've said so.
# The model priority is your personal order for reaching for / escalating between
# models (cheapest-first is the usual convention), highest priority first.
#
# Usage:
#   ./config.sh                                             interactive prompts
#   ./config.sh --platform claude,grok --fleet --language node \
#     --model-priority nim,grok,claude:sonnet,claude:opus,claude:fable \
#     --orchestrator claude:opus   non-interactive
#   ./config.sh --review-batch off                          machine default for /review batching
#   ./config.sh --show                                      print saved defaults and exit
#
# Preferred orchestrator: who should plan/coordinate long-horizon work; written
# into each scaffold's ANCHOR-CONVENTIONS.md so lesser models recommend it.
#
# Backs the /config command in Claude Code and Grok Build — see
# .claude/commands/config.md and platforms/grok-build/commands/config.md.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_DIR="${ANCHOR_CONFIG_DIR:-$HOME/.config/anchor}"
CONFIG_FILE="$CONFIG_DIR/defaults"
HELP_URL="https://carefreeinv.com/anchor"

VALID_PLATFORMS=(claude grok nemotron local chat opencode pi codex)
VALID_LOCAL_MODELS=(qwen3 gemma3 mistral-small deepseek-r1-distill llama33)
# Model-priority tokens: a known provider, optionally with a free-form ":<model/tier>"
# (e.g. claude:sonnet, openai:gpt-5, gemini:2.5-pro). Provider is validated; the model
# after ":" is free-form so specific versions never go stale in a hardcoded list.
VALID_PRIORITY_PROVIDERS=(claude openai chatgpt gemini grok nim local chat)

usage() {
  cat <<'EOF'
Usage:
  ./config.sh                                             interactive prompts
  ./config.sh --platform claude,grok --fleet --language node \
    --model-priority nim,grok,claude:sonnet,claude:opus,claude:fable \
    --orchestrator claude:opus                                    non-interactive
  ./config.sh --review-batch on|off                       does bare /review batch by default?
  ./config.sh --model-priority-high nim,claude:opus       change per-effort lists only
  ./config.sh --show                                      print saved defaults and exit

Platforms: claude, grok, nemotron, local:<model>, chat, opencode, pi, codex
Local models: qwen3, gemma3, mistral-small, deepseek-r1-distill, llama33
Language: free-form (e.g. node, python, rust, go, java, ruby, dotnet, php) — proposed
          as the default answer in anchor.py's framework survey, never enforced.
Model priority: ordered, comma-separated, highest priority first. Providers:
          claude, openai (ChatGPT), gemini, grok, nim, local, chat — optionally with a
          specific model after a colon (claude:sonnet, openai:gpt-5, gemini:2.5-pro).
Per-effort priority: --model-priority-low, -medium, -high, -xhigh take the same
          comma-separated tokens for one reasoning-effort level. The fleet reorders its
          endpoints only for a level with its own list; elsewhere --model-priority is the
          order shown. Omitted → keeps the saved list; "" clears it.
          Given without other options, only these lists change (no platform needed).
Review batch: on|off — machine default for whether bare /review runs in batch mode
          (default on when unset). A project's `**Review batch:**` convention overrides it;
          `/review --no-batch` overrides both for one run. Omitted → keeps the saved value.
Orchestrator: single token (same form as priority entries) — preferred planner/coordinator
          for scaffolded projects. If omitted and priority is set, defaults to the last
          priority token (frontier end of a cheapest-first list).
EOF
}

platform_arg=""
fleet_flag="0"
language_arg=""
priority_arg=""
orchestrator_arg=""
review_batch_arg=""
show_only="0"
EFFORT_LEVELS=(low medium high xhigh)
effort_given="0"
other_arg="0"

set_effort_arg() {
  local level="$1" l
  for l in "${EFFORT_LEVELS[@]}"; do
    if [ "$l" = "$level" ]; then
      printf -v "effort_arg_$level" '%s' "$2"
      effort_given="1"
      return 0
    fi
  done
  echo "Unknown effort level '$level'. Valid: ${EFFORT_LEVELS[*]}." >&2
  exit 1
}

effort_key() {
  printf 'MODEL_PRIORITY_%s' "$(printf '%s' "$1" | tr '[:lower:]' '[:upper:]')"
}

while [ $# -gt 0 ]; do
  case "$1" in
    --model-priority-*=*)
      level="${1#--model-priority-}"
      set_effort_arg "${level%%=*}" "${1#*=}"; shift; continue ;;
    --model-priority-*)
      level="${1#--model-priority-}"
      if [ $# -lt 2 ]; then
        echo "$1 needs a value." >&2; exit 1
      fi
      set_effort_arg "$level" "$2"; shift 2; continue ;;
    --show|-h|--help) ;;
    *) other_arg="1" ;;
  esac
  case "$1" in
    --platform) platform_arg="$2"; shift 2 ;;
    --platform=*) platform_arg="${1#--platform=}"; shift ;;
    --fleet) fleet_flag="1"; shift ;;
    --language) language_arg="$2"; shift 2 ;;
    --language=*) language_arg="${1#--language=}"; shift ;;
    --model-priority) priority_arg="$2"; shift 2 ;;
    --model-priority=*) priority_arg="${1#--model-priority=}"; shift ;;
    --orchestrator) orchestrator_arg="$2"; shift 2 ;;
    --orchestrator=*) orchestrator_arg="${1#--orchestrator=}"; shift ;;
    --review-batch) review_batch_arg="$2"; shift 2 ;;
    --review-batch=*) review_batch_arg="${1#--review-batch=}"; shift ;;
    --show) show_only="1"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 1 ;;
  esac
done

if [ "$show_only" = "1" ]; then
  if [ -f "$CONFIG_FILE" ]; then
    echo "Saved defaults ($CONFIG_FILE):"
    cat "$CONFIG_FILE"
    flat="$(sed -n 's/^MODEL_PRIORITY=//p' "$CONFIG_FILE" | tail -n 1)"
    echo "Model priority by effort level:"
    for level in "${EFFORT_LEVELS[@]}"; do
      own="$(sed -n "s/^$(effort_key "$level")=//p" "$CONFIG_FILE" | tail -n 1)"
      if [ -n "$own" ]; then
        echo "  $level: $own"
      else
        echo "  $level: (no own list; flat list: ${flat:-none saved})"
      fi
    done
  else
    echo "No saved defaults yet. Run ./config.sh to set them."
  fi
  exit 0
fi

validate_platform_key() {
  local key="$1" base sub ok m
  base="${key%%:*}"
  sub="${key#*:}"
  ok="0"
  for p in "${VALID_PLATFORMS[@]}"; do
    if [ "$p" = "$base" ]; then
      ok="1"
    fi
  done
  if [ "$ok" != "1" ]; then
    echo "Unknown platform '$key'. Valid: ${VALID_PLATFORMS[*]} (local also takes local:<model>)." >&2
    exit 1
  fi
  if [ "$base" = "local" ]; then
    if [ "$sub" = "local" ] || [ -z "$sub" ]; then
      echo "local requires a model, e.g. local:qwen3. Valid: ${VALID_LOCAL_MODELS[*]}" >&2
      exit 1
    fi
    ok="0"
    for m in "${VALID_LOCAL_MODELS[@]}"; do
      if [ "$m" = "$sub" ]; then
        ok="1"
      fi
    done
    if [ "$ok" != "1" ]; then
      echo "Unknown local model '$sub'. Valid: ${VALID_LOCAL_MODELS[*]}" >&2
      exit 1
    fi
  fi
}

validate_priority_key() {
  local key="$1" base ok p
  base="${key%%:*}"   # provider before an optional ":<model/tier>"
  ok="0"
  for p in "${VALID_PRIORITY_PROVIDERS[@]}"; do
    if [ "$p" = "$base" ]; then
      ok="1"
    fi
  done
  if [ "$ok" != "1" ]; then
    echo "Unknown model provider '$base' in '$key'. Valid providers: ${VALID_PRIORITY_PROVIDERS[*]}." >&2
    echo "Add a specific model after a colon, e.g. claude:sonnet, openai:gpt-5, gemini:2.5-pro." >&2
    exit 1
  fi
}

# Validate a comma-separated token list; print it trimmed and lowercased.
priority_csv_from() {
  # Runs in a command substitution, where set -e does not apply: check every step.
  local part cleaned csv="" raw_parts=()
  if [ -z "$1" ]; then
    return 0
  fi
  # read stops at a newline and xargs eats a backslash: refuse both.
  case "$1" in
    *$'\n'*|*\\*) echo "Invalid model list: $1" >&2; return 1 ;;
  esac
  IFS=',' read -ra raw_parts <<< "$1"
  for part in ${raw_parts[@]+"${raw_parts[@]}"}; do
    cleaned="$(echo "$part" | xargs | tr '[:upper:]' '[:lower:]'; exit "${PIPESTATUS[1]}")" || {
      echo "Invalid model token: $part" >&2; return 1; }
    if [ -z "$cleaned" ]; then
      if [ -n "${part//[[:space:]]/}" ]; then
        echo "Invalid model token: $part" >&2; return 1
      fi
      continue
    fi
    validate_priority_key "$cleaned"
    csv="${csv:+$csv,}$cleaned"
  done
  if [ -z "$csv" ]; then
    echo "No model token in '$1' (pass \"\" to clear a list)." >&2; return 1
  fi
  printf '%s' "$csv"
}

# Per-effort lists: a given flag replaces (or, empty, clears) the saved list;
# an omitted one keeps it. Validated here so a bad token writes nothing.
effort_lines=()
for level in "${EFFORT_LEVELS[@]}"; do
  value=""
  given="effort_arg_$level"
  if [ -n "${!given+set}" ]; then
    value="$(priority_csv_from "${!given}")" || exit 1
  elif [ -f "$CONFIG_FILE" ]; then
    value="$(sed -n "s/^$(effort_key "$level")=//p" "$CONFIG_FILE" | tail -n 1)"
  fi
  if [ -n "$value" ]; then
    effort_lines+=("$(effort_key "$level")=$value")
  fi
done

# Only per-effort flags: rewrite those lines and leave every other setting alone.
if [ "$effort_given" = "1" ] && [ "$other_arg" = "0" ]; then
  mkdir -p "$CONFIG_DIR"
  kept=""
  if [ -f "$CONFIG_FILE" ]; then
    kept="$(grep -aEv '^MODEL_PRIORITY_(LOW|MEDIUM|HIGH|XHIGH)=' "$CONFIG_FILE" || true)"
  fi
  # Written in place, so a symlinked file stays a link and keeps its mode.
  {
    if [ -n "$kept" ]; then
      printf '%s\n' "$kept"
    fi
    if [ "${#effort_lines[@]}" -gt 0 ]; then
      printf '%s\n' "${effort_lines[@]}"
    fi
  } > "$CONFIG_FILE"
  echo "Saved per-effort model priority to $CONFIG_FILE"
  if [ "${#effort_lines[@]}" -gt 0 ]; then
    printf '  %s\n' "${effort_lines[@]}"
  fi
  exit 0
fi

echo "Anchor setup — $HELP_URL"
echo

platform_keys=()
language="$(echo "$language_arg" | xargs | tr '[:upper:]' '[:lower:]')"
priority_raw="$priority_arg"

if [ -n "$platform_arg" ]; then
  IFS=',' read -ra platform_keys <<< "$platform_arg"
elif [ -t 0 ]; then
  echo "Which platform(s) do you want as your default?"
  echo "  1. claude     Claude Code"
  echo "  2. grok       Grok Build"
  echo "  3. nemotron   NVIDIA NIM / Nemotron"
  echo "  4. local      Local models (Qwen3, Gemma 3, Mistral Small, DeepSeek-R1 distill, Llama 3.3)"
  echo "  5. chat       Generic chat UI (ChatGPT-style, no tool execution)"
  echo "  6. opencode   OpenCode (AGENTS.md-based)"
  echo "  7. pi         Pi (AGENTS.md-based, Agent Skills spec)"
  echo "  8. codex      OpenAI Codex CLI (AGENTS.md-based)"
  echo
  read -rp "Enter numbers, comma-separated (e.g. 1,2): " raw_choice
  if [ -z "$raw_choice" ]; then
    echo "No selection made. Aborting." >&2
    exit 1
  fi
  nums=()
  IFS=',' read -ra nums <<< "$raw_choice"
  for n in "${nums[@]}"; do
    n="$(echo "$n" | xargs)"
    case "$n" in
      1) platform_keys+=("claude") ;;
      2) platform_keys+=("grok") ;;
      3) platform_keys+=("nemotron") ;;
      4)
        read -rp "Which local model(s)? (${VALID_LOCAL_MODELS[*]}): " local_raw
        local_names=()
        IFS=',' read -ra local_names <<< "$local_raw"
        for lm in "${local_names[@]}"; do
          lm="$(echo "$lm" | xargs)"
          if [ -n "$lm" ]; then
            platform_keys+=("local:$lm")
          fi
        done
        ;;
      5) platform_keys+=("chat") ;;
      6) platform_keys+=("opencode") ;;
      7) platform_keys+=("pi") ;;
      8) platform_keys+=("codex") ;;
      *) echo "Invalid selection '$n'." >&2; exit 1 ;;
    esac
  done
  echo
  read -rp "Include fleet/orchestration tooling (scripts/, mcp/) by default? [y/N]: " fleet_raw
  case "$fleet_raw" in
    y|Y|yes|Yes) fleet_flag="1" ;;
  esac
  if [ -z "$language" ]; then
    echo
    read -rp "Default language/framework for blank/undetectable projects (e.g. node, python, rust, go, java, ruby, dotnet, php; blank for none): " language_raw
    language="$(echo "$language_raw" | xargs | tr '[:upper:]' '[:lower:]')"
  fi
  if [ -z "$priority_raw" ]; then
    echo
    echo "Rank the models you reach for, highest priority first (comma-separated)."
    echo "The usual convention is cheapest-first, escalating to frontier last."
    echo "Providers: claude, openai (ChatGPT), gemini, grok, nim, local, chat —"
    echo "add a specific model after a colon, e.g. claude:sonnet, openai:gpt-5, gemini:2.5-pro."
    read -rp "e.g. nim,grok,openai:gpt-5,claude:sonnet,claude:opus,claude:fable (blank to skip): " priority_input
    priority_raw="$priority_input"
  fi
  if [ -z "$orchestrator_arg" ]; then
    echo
    echo "Preferred orchestrator for new projects (plans multi-step work; lesser models defer to it)."
    echo "Same token form as model priority (e.g. claude:opus, grok, nim). Blank = last priority token."
    read -rp "Preferred orchestrator (blank to infer from priority): " orch_input
    orchestrator_arg="$(echo "$orch_input" | xargs | tr '[:upper:]' '[:lower:]')"
  fi
else
  echo "No --platform given and no interactive terminal available." >&2
  usage >&2
  exit 1
fi

if [ "${#platform_keys[@]}" -eq 0 ]; then
  echo "No platform selected. Aborting." >&2
  exit 1
fi

for key in "${platform_keys[@]}"; do
  validate_platform_key "$key"
done

platforms_csv="$(IFS=,; echo "${platform_keys[*]}")"

# Model priority: split the raw csv, trim/lowercase each token, validate the provider.
priority_keys=()
if [ -n "$priority_raw" ]; then
  raw_parts=()
  IFS=',' read -ra raw_parts <<< "$priority_raw"
  for p in "${raw_parts[@]}"; do
    p="$(echo "$p" | xargs | tr '[:upper:]' '[:lower:]')"
    if [ -n "$p" ]; then
      priority_keys+=("$p")
    fi
  done
  for key in "${priority_keys[@]}"; do
    validate_priority_key "$key"
  done
fi
priority_csv="$(IFS=,; echo "${priority_keys[*]:-}")"

# Preferred orchestrator: explicit flag/prompt, else last priority token.
orchestrator="$(echo "$orchestrator_arg" | xargs | tr '[:upper:]' '[:lower:]')"
if [ -z "$orchestrator" ] && [ "${#priority_keys[@]}" -gt 0 ]; then
  orchestrator="${priority_keys[${#priority_keys[@]}-1]}"
fi
if [ -n "$orchestrator" ]; then
  validate_priority_key "$orchestrator"
fi

# Review batch: explicit flag, else keep whatever was saved before (this script otherwise
# rewrites the whole file, so an omitted setting would silently reset to the built-in default).
review_batch="$(echo "$review_batch_arg" | xargs | tr '[:upper:]' '[:lower:]')"
if [ -z "$review_batch" ] && [ -f "$CONFIG_FILE" ]; then
  review_batch="$(sed -n 's/^REVIEW_BATCH=//p' "$CONFIG_FILE" | tail -n 1 | xargs)"
fi
case "$review_batch" in
  ""|on|off) ;;
  *) echo "Unknown --review-batch '$review_batch'. Valid: on, off." >&2; exit 1 ;;
esac

mkdir -p "$CONFIG_DIR"
{
  echo "# Written by config.sh on $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "PLATFORMS=$platforms_csv"
  echo "FLEET=$fleet_flag"
  if [ -n "$language" ]; then
    echo "LANGUAGE=$language"
  fi
  if [ -n "$priority_csv" ]; then
    echo "MODEL_PRIORITY=$priority_csv"
  fi
  if [ -n "$orchestrator" ]; then
    echo "ORCHESTRATOR=$orchestrator"
  fi
  if [ -n "$review_batch" ]; then
    echo "REVIEW_BATCH=$review_batch"
  fi
  if [ "${#effort_lines[@]}" -gt 0 ]; then
    printf '%s\n' "${effort_lines[@]}"
  fi
} > "$CONFIG_FILE"

echo
echo "Saved defaults to $CONFIG_FILE"
if [ -n "$language" ]; then
  echo "Default language/framework: $language (proposed, not forced, when anchor.py can't detect one)"
fi
if [ -n "$priority_csv" ]; then
  echo "Model priority (highest first): $priority_csv"
fi
if [ -n "$review_batch" ]; then
  echo "/review batch by default: $review_batch (per-project: anchor --set-review-batch on|off)"
fi
if [ -n "$orchestrator" ]; then
  echo "Preferred orchestrator: $orchestrator"
  echo "  (per-project change later: cd project && anchor --set-orchestrator <token>)"
fi
echo
echo "From now on, this scaffolds a project using those defaults automatically:"
echo "  cd <project-dir> && $REPO_ROOT/bin/anchor init"
echo "  # or: $REPO_ROOT/bin/anchor init <project-dir>"
echo

fleet_suffix=""
if [ "$fleet_flag" = "1" ]; then
  fleet_suffix=" --fleet"
fi

echo "Equivalent explicit command:"
echo "  $REPO_ROOT/bin/anchor init <project-dir> --platform $platforms_csv$fleet_suffix"
if [ -n "$language" ]; then
  echo "(anchor.py will still detect a project's real framework first and only fall back to"
  echo " '$language' when it can't — pass --framework $language yourself to force it instead.)"
fi
echo
echo "Tip: symlink bin/anchor onto your PATH (see README) so you can run 'anchor init' in a project"
echo "folder (defaults to cwd) or 'anchor init <project-dir>' from anywhere."
echo
echo "Need help? $HELP_URL"
