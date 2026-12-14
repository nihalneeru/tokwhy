## Why Claude session `c3f1a9d2` used its tokens

> Add offline caching for map tiles, then fix the flaky tile-loader test

`~/code/trailmap` · claude-sonnet-5-5 · 2h06m active over 2 days · 84 requests  
12.5M input · 95% cached · 54.6k output · peak context 266.9k

**In short:** most of the cost came from re-sending a long conversation (66%) and big tool outputs riding along in context (25%).

### Where the cost went

| Part | Share |
| --- | ---: |
| cached input | 50% |
| cache writes | 32% |
| output | 11% |
| subagents | 7% |

### Why

1. **Long conversation re-sent with every request** (66%)  
   Conversation history grew to ~238.9k tokens and was re-sent with every request.
   - on average each request carried ~120.4k tokens of history, peaking at ~238.9k
   - the prompt passed 100k tokens at request 26
   - it was never compacted
   - *Fix:* Start a fresh session for each task, or compact once a subtask is done.

2. **Big tool outputs kept in context** (25%)  
   21 large tool results stayed in context and were re-sent with every later request.
   - Read src/tiles/TileCache.ts: 11 runs of up to ~4.5k tokens, ~2.1M re-sent
   - Bash pnpm test --run: 10 runs of up to ~4.0k tokens, ~1.7M re-sent
   - *Fix:* Ask for narrower output (line ranges, `head`, `rg -l`, quiet test flags), or compact after big dumps.

3. **Cache misses** (21%)  
   3 cache misses re-processed ~440.1k prompt tokens at full price.
   - session resumed after a break of over 1 h: 2 requests, ~297.6k tokens
   - idle longer than the 5 min cache lifetime: 1 request, ~142.5k tokens
   - *Fix:* Avoid long pauses mid-task, keep one model per session, and do not edit instruction files while a session runs.

4. **Fixed prompt re-sent with every request** (15%)  
   A ~28.0k-token fixed prompt was re-sent with all 84 requests.
   - system prompt, tool and MCP schemas, skills, AGENTS.md / CLAUDE.md
   - *Fix:* Turn off MCP servers and skills the task does not need, and keep instruction files short.

5. **Unchanged files read again** (12%)  
   10 re-reads of 1 file that had not changed.
   - src/tiles/TileCache.ts: read 11x, ~45.0k tokens of repeats
   - *Fix:* Point the agent at the lines it needs, or keep key files summarised in AGENTS.md / CLAUDE.md so it does not reopen them.

6. **Output and reasoning** (11%)  
   54.6k output tokens over 84 requests.
   - *Fix:* Lower reasoning effort for routine steps.

7. **Subagents** (7%)  
   2 subagents each built up their own context.
   - 6 requests, 339.0k input: "Find every place that fetches map tiles over the network"
   - 6 requests, 339.0k input: "Check how the service worker caches other assets"
   - *Fix:* Give subagents narrow tasks, and do not fan out for work one thread can do.

<sub>Shares are estimates from list-price ratios. Causes overlap, so they do not add up to 100%. Made with tokwhy.</sub>
