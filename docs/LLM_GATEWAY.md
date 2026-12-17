# LLM gateway: one or more Ollama hosts

The voicebot calls a local LLM for two jobs: grounded knowledge base answers and labelling a phrase the rules could not label. The gateway lets those calls go to several Ollama servers, for example the RTX 4060 box, a MacBook and a Mac mini. When one server is off or asleep, the call goes to the next. Speech recognition and speech synthesis stay on the demo host; only the LLM calls move.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `VOICEBOT_LLM_HOSTS` | `OLLAMA_URL` | Comma-separated hosts, each `http://host:port` or `http://host:port\|model`. Order matters for failover. Plain HTTP only, as Ollama serves on the LAN; prefer IP addresses, which need no name lookup. |
| `VOICEBOT_LLM` | `aisingapore/Gemma-SEA-LION-v4.5-E2B-IT` | Model for any host that does not name its own. |
| `VOICEBOT_LLM_POLICY` | `failover` | `failover`: always try the hosts in list order. `round_robin`: rotate the first host on each call. Both skip a host that is down. The rotation counts resting hosts too, so a resting host's turns go to the host after it (three hosts, one resting: 0, 2/3 and 1/3 of calls). |
| `VOICEBOT_LLM_CONNECT_SECS` | `0.5` | The name lookup and the connection together must finish within this one window, or the host is skipped (a sleeping laptop). A host name that the operating system never resolves keeps one background thread until it does; calls do not wait for it. |
| `VOICEBOT_LLM_TIMEOUT` | `8` | Longest time one host gets, from lookup to the last byte of the answer. |
| `VOICEBOT_LLM_BUDGET` | same as the timeout | Hard limit for all attempts in one call; a slow or trickling reply is cut at it. When it runs out, the bot uses its built-in fallback reply. |
| `VOICEBOT_LLM_RETRY_SECS` | `30` | A host that failed rests this long, then one call checks whether it is back. |

A bad value stops the server at startup with an error that names the variable but never prints the value, so a mistyped login is not echoed into a log.

Time limits apply per LLM call. One voice turn can make more than one call (a whole-turn intent check plus a segment label, or two knowledge base questions), each with its own budget. With the budget equal to the timeout, a host that accepts the call and then stalls uses the whole budget and the backup is not tried. To leave time for a backup, set the budget above the timeout.

Example on the RTX 4060 box, with the MacBook first and the local model as backup:

```
VOICEBOT_LLM_HOSTS=http://192.0.2.21:11434|<bigger model tag>,http://localhost:11434
VOICEBOT_LLM_POLICY=failover
VOICEBOT_LLM_TIMEOUT=5
VOICEBOT_LLM_BUDGET=9
```

Worst case per call with these settings: a refused or sleeping Mac costs about 0.5 s before the local model is tried; a Mac that accepts and then stalls costs 5 s, and the local model gets the remaining 4 s.

Use the Mac's LAN address. Add the Mac mini as a third entry when it is ready.

## Check the hosts

```
python -m voicebot.llm
```

For each host, this prints whether it is reachable, whether its model is pulled, and how long a one-word reply takes. It prints no prompts or answers.

## See which machine answered

The demo server writes one line per LLM call to its log (stderr), for example:

```
04:35:05 llm: answered by 192.0.2.7:11434 (aisingapore/Gemma-SEA-LION-v4.5-E2B-IT) in 320 ms, call 826 ms; failed: 192.0.2.9:11434 506 ms
04:35:06 llm: answered by 192.0.2.7:11434 (aisingapore/Gemma-SEA-LION-v4.5-E2B-IT) in 85 ms, call 85 ms; resting: 192.0.2.9:11434
04:35:09 llm: no machine answered in 9000 ms, using the built-in reply
```

"failed" lists machines tried before the one that answered, "resting" lists machines skipped after a recent failure. The line holds machine names, the model and times only, never the question or the answer. Turns handled by the built-in rules (greetings, card block, balance) make no LLM call and write no line. Set `VOICEBOT_LLM_LOG=0` to turn the lines off.

## Set up Ollama on a Mac (owner steps)

1. Install Ollama for macOS and pull the model: `ollama pull <model tag>`.
2. Make it listen on the local network: `launchctl setenv OLLAMA_HOST 0.0.0.0`, then quit and reopen Ollama.
3. Allow incoming connections for Ollama in the macOS firewall prompt. Keep the Mac on the home network only. Never forward port 11434 on the router or put it behind the Cloudflare tunnel.
4. Keep it awake during the demo (Battery or Energy settings, or `caffeinate -s` in a terminal).
5. On the RTX 4060 box, add the Mac to `VOICEBOT_LLM_HOSTS`, run `python -m voicebot.llm`, then restart the demo server.

## Privacy

Only redacted text reaches the LLM: identifiers are placeholders such as `[CARD_1]`, and secrets are never stored. Ollama on the LAN is plain HTTP without a login, so anyone on the same network could send it prompts, and anyone who can watch the network can read the redacted questions, the knowledge base passages and the answers. Use it only on a trusted home network.

The gateway connects to each host directly: it ignores system proxy settings and does not follow redirects, so a call never goes anywhere other than the listed host.
