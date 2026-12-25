# Twiggy Genie

India AI Open Round 2 · AI Engineer (Build)

A competition-ready **working v1 foundation** for natural-language food ordering. It combines a commerce REST API, the official MCP Python SDK over Streamable HTTP, and a responsive streaming Genie chat with a live cart. Uses the provided 120 restaurants and 3,000 dishes with their original IDs. Offline mode works without an LLM API key.

## Run locally (Windows / VS Code)

Extract this repository and open the twiggy-genie directory in VS Code, then open PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

If activation is blocked, use `.venv\Scripts\python.exe` instead of `python` directly (do not disable security policies). Python 3.12 is the tested runtime. For Linux/macOS: `python3.12 -m venv .venv; source .venv/bin/activate`, then install and serve as above.

Open http://127.0.0.1:8000 in your browser. Swagger docs: http://127.0.0.1:8000/docs. Set city, diet, allergens and budget, save profile, and ask:

> Order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian.

After the preview, say `yes`. Use `track order` or watch the live tracking panel. Sign up/sign in with email and password, or use the fresh demo/evaluation profile. Profile changes clear the cart. The website is a simulation; no real food or payment is ordered.

## Evaluation contract (exact endpoint)

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

PowerShell:
```powershell
$body = @{diet="veg";allergens=@("peanut");city="Bengaluru";budget=500} | ConvertTo-Json
$token = (Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType "application/json" -Body $body).token
$token
```

Creates a new isolated user and returns `{"token":"...","user_id":"..."}`. Use the token in `Authorization: Bearer <token>`. Supports diet `veg`, `jain`, `eggetarian`, `nonveg`. Optional address, lat and lng. Tokens expire after seven days.

MCP endpoint: **http://127.0.0.1:8000/mcp** (Streamable HTTP). The SDK serves proper MCP initialization, tool listing, JSON schemas and structured results. In an MCP client that supports remote HTTP bearer authentication, specify the URL and Authorization header. For MCP Inspector, run `npx @modelcontextprotocol/inspector` on a machine with Node and npm network access, choose Streamable HTTP, enter URL, and supply the bearer token under authentication/custom headers. Inspector UI labels may differ by release. The included tests use the real Python SDK client instead of mocking MCP.

| Tool | Main inputs | Purpose |
|---|---|---|
| search_restaurants | city, cuisine, diet, max_price, min_rating, max_eta_minutes, exclude_allergens, min_spice, max_spice, query, restaurant_name | Matching open restaurants and safe dishes |
| get_menu | restaurant_id | Catalogue with eligibility flags |
| add_to_cart | dish_id, quantity, replace | Add/set/remove (quantity=0), server-side validation |
| view_cart | none | User's items, total, ETA |
| preview_order | acknowledge_high_total (optional) | Preview and server-generated confirmation ID |
| place_order | confirmation_id | One-time authorized cart snapshot |
| track_order | order_id | Simulated lifecycle |
| cancel_order | order_id | Cancel before out for delivery |

Search is city-scoped to the authenticated profile. Price filter is per dish, whereas the budget is the entire cart. Tool result errors contain a clear policy explanation.

## REST routes
- POST /api/eval/token, /api/auth/register, /api/auth/login
- GET /api/profile, PUT /api/profile
- GET /api/restaurants, /api/restaurants/{restaurant_id}/menu
- GET /api/cart, POST /api/cart
- POST /api/orders/preview, POST /api/orders, GET /api/orders
- GET /api/orders/{order_id}, POST /api/orders/{order_id}/cancel
- GET /api/orders/{order_id}/events (SSE)
- POST /api/chat (SSE tool lifecycle and response)
- GET /health

## Optional LLM
The default rule-based planner is deliberately reproducible and does not charge for LLM calls. To enable OpenAI-compatible intent extraction, set environment variables before starting Uvicorn (PowerShell):

```powershell
$env:LLM_API_KEY="your-provider-key"
$env:LLM_BASE_URL="https://api.openai.com/v1"
$env:LLM_MODEL="gpt-4o-mini"
```

The LLM expands the interpretation of natural language; the agent still uses MCP for all commerce actions and explicit confirmation logic. The optional provider path was not live-tested; it requires a valid API key and accessible network. Do not commit credentials.

## Tests and evaluations

Keep the server running. In a second terminal with the virtual environment activated:
```bash
python tests/safety.py
python tests/chat_flow.py
python evals.py --base http://127.0.0.1:8000 --out evaluation.json
```
The first script tests real Streamable HTTP SDK calls and REST isolation. The second runs the 40 provided intents from the original file with fresh users. See evaluation.json for each case. Latency includes chat streaming and confirmations. Cost is zero for deterministic mode; configure both rate variables for LLM cost estimates.

### Measured results (local deterministic mode, final rerun)

| Metric | Result |
|---|---:|
| Official sample intents | 40 |
| Passed | 34 |
| Task success rate | 85% |
| Recorded constraint violations | 0 |
| Execution errors | 0 |
| Average MCP tool calls per intent (including confirmation) | 3.83 |
| Average end-to-end chat latency | 915.46 ms |
| LLM API cost | $0.00 |

Both integration scripts passed on the local app. The six failed cases are 5, 6, 15, 20, 29 and 34: unavailable restaurant/dish or no safe affordable match in the user's city. Case 5 additionally cannot reach the expected high-value confirmation because the requested order is unavailable and the profile cap is ₹400. A separate high-value integration test verifies the extra approval flow. These metrics are local, not official competition evaluation or a guarantee of hidden-test success.

## Deploy
Build a single-instance Docker deployment with a persistent writable volume:
```bash
docker build -t twiggy-genie .
docker run --rm -p 8000:8000 -e PUBLIC_URL=http://localhost:8000 -v twiggy-db:/app/storage twiggy-genie
```
On a hosted container platform set `PUBLIC_URL` to the deployed HTTPS origin, configure the port and ensure SQLite storage persists; set `INTERNAL_MCP_URL` if local port differs. Keep `ENABLE_EVAL_TOKENS=true` for the competition because tests must obtain fresh bearer tokens. For a real non-evaluation deployment, disable the unauthenticated test token route, implement rate limits, secure cookie/token strategy, OAuth onboarding as needed, HTTPS, monitoring and a persistent shared database. Do not use real customer secrets with this demo.

## Submission checklist
- Test the app locally; verify specific requirements using Swagger and MCP Inspector.
- Create a new public GitHub repository after the brief unlocks; commit code, original IDs, documentation and evaluation report. Check challenge dataset redistribution terms before making data files public.
- Deploy to a publicly reachable HTTPS host, with MCP endpoint and eval token route enabled for judging.
- Make a brief demo showing safety checks, preview/confirmation, tracking, multi-turn edit and actual MCP calls.
- Add hosted URL, repository URL and the evaluation metrics to the submission form.

## Known limitations
- Some intents name dishes or restaurants not present in the city (e.g. Spice House 7 in Bengaluru, paneer biryani in Pune). We refuse or ask for alternatives rather than fabricate stock. A configured default budget is enforced as a total cap, requiring explicit profile update if exceeded.
- Real geocoding, actual food availability, delivery and payments are not implemented; ETA uses coordinates or demo city centres.
- Default planner handles English ordering and a small set of Hinglish phrases, not arbitrary conversational language. Optional LLM integration requires testing with your own provider.
- Preference memory, voice and group orders are not implemented. Local MVP only; public hosting and external Inspector verification remain to be completed.
