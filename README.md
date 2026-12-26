# Twiggy Genie

**AI-powered, voice-enabled food ordering with grounded recommendations, group carts and verified sandbox checkout.**

[Live demo](https://twiggy-genie-eano.onrender.com/) · [GitHub repository](https://github.com/anurag12-py/twiggy-genie) · [API documentation](https://twiggy-genie-eano.onrender.com/docs) · [Health check](https://twiggy-genie-eano.onrender.com/health)

**India AI Open — Round 2 | AI Engineer (Build)**

![Illustrative Indian meal spread from the Twiggy Genie interface](web/hero-food.png)

> This is a portfolio and competition demonstration. The catalogue, prices, review data, delivery estimates and food-order fulfilment are simulated. Razorpay is configured for **Test Mode only**. No real money or food orders are collected.

## Overview

Twiggy Genie helps users discover meals that match their preferences, budget, diet and listed allergens using everyday language. It combines a responsive streaming chat interface with an authenticated FastAPI backend, the official Model Context Protocol (MCP) Python SDK and server-side commerce validation.

Unlike an assistant that can invent catalogue entries or autonomously place orders, Genie grounds its recommendations in the supplied dataset. Users select dishes and restaurants, explicitly add food to the cart, review itemized pricing and approve checkout.

| Catalogue | Release evaluation | Mean chat-turn latency | Deployment |
|---|---:|---:|---|
| 120 restaurants · 3,000 dishes | 34/40 (85%) | 1.68 s | Render · Docker |

## Key features

| Feature | Description |
|---|---|
| Conversational ordering | Natural-language requests, clarification, context-aware follow-ups, and explicit dish and restaurant selection. |
| Grounded recommendations | Eligible catalogue entries, restaurant comparison, simulated ratings, discounts, and estimated arrival times. |
| Allergy and dietary safeguards | Allergy confirmation, restriction preservation, listed-allergen filtering and server-side eligibility checks. |
| Smart food context | Local meal-time and available Open-Meteo weather data influence recommendation ranking. |
| Multilingual voice | Browser speech recognition, language selection, speech playback, selected instant Hindi translations and optional Gemini-assisted translation. |
| Budget-aware billing | Item totals, delivery and packaging fees, offers and remaining budget are calculated on the server. |
| Razorpay Test checkout | Verified sandbox payments for individual orders; clearly labelled no-payment demo fallback. |
| Collaborative group ordering | Shareable invitations, member-controlled food selection, a shared cart, host-controlled checkout and protected group deletion. |
| Tracking and history | Simulated delivery lifecycle, order-status streaming, history and cancellation where permitted. |
| User profiles | Guest sessions, account authentication, saved preferences and isolated carts and orders. |

## System architecture

The LLM assists with language interpretation and translation; it does not authorize payments, override safety restrictions or invent food availability. The backend applies commerce rules independently of the model.

```mermaid
flowchart LR
    U["User"] --> UI["Web UI<br/>HTML, CSS, JS"]
    UI -->|"REST + SSE"| API["FastAPI"]
    API --> A["Genie agent<br/>Intent and conversation"]
    A <-->|"Optional AI assistance"| L["Gemini API"]
    A <-->|"Streamable HTTP"| MCP["MCP server"]
    API --> C["Commerce, billing<br/>and group services"]
    MCP --> C
    C --> DB["SQLite<br/>Users, carts, orders, groups"]
    C --> CAT["JSON catalogue<br/>120 restaurants, 3,000 dishes"]
    C --> R["Razorpay Test API"]
    R -->|"Payment verification"| C
    A --> W["Meal-time and weather context"]
```

### Ordering workflow

1. Describe a meal, budget or dietary preference.
2. Confirm allergy information and clarify ambiguous requests.
3. Discover eligible dishes and compare restaurants.
4. Explicitly choose a dish and add it to the cart.
5. Review itemized pricing, delivery estimate and total.
6. Approve checkout; where Razorpay Test mode is enabled, complete and verify the sandbox payment.
7. Review the simulated order in history and track its delivery status.

Try:

> Suggest vegetarian food under ₹300. No peanuts, and I prefer something mildly spicy.

If a requested item is unavailable or incompatible with restrictions, the agent should explain the constraint rather than silently substitute an unrelated dish.

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | HTML5, CSS3, vanilla JavaScript, browser speech APIs |
| Backend | Python 3.13, FastAPI, Uvicorn, Pydantic |
| AI / NLP | Gemini API (OpenAI-compatible interface), intent parsing and multilingual input |
| Tool orchestration | Official MCP Python SDK, Streamable HTTP, bearer authentication |
| Streaming | Server-sent events (SSE) for chat and order events |
| Storage | SQLite and JSON catalogue files |
| Context | Meal-time classification, Open-Meteo weather information |
| Payment integration | Razorpay Python SDK, Test Mode and signature verification |
| Deployment | Docker, Render and GitHub |

## Getting started

Requirements: Git, Python 3.13 and a supported browser. VS Code is recommended. Node.js is needed only for the optional MCP Inspector, not to run the application.

### Windows / PowerShell

```powershell
git clone https://github.com/anurag12-py/twiggy-genie.git
cd twiggy-genie
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If activation is blocked, use `.\.venv\Scripts\python.exe` instead of `python`. Do not disable system security policies.

### Linux / macOS

```bash
git clone https://github.com/anurag12-py/twiggy-genie.git
cd twiggy-genie
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### Environment configuration

Create a private `.env` in the repository root, using `.env.example` as a starting point. The following is a safe demo configuration:

```dotenv
# Optional Gemini integration
LLM_API_KEY=
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_MODEL=gemini-3.1-flash-lite

# Checkout without payment
TWIGGY_PAYMENT_MODE=simulation
TWIGGY_ENABLE_DEMO_FALLBACK=true
ENABLE_EVAL_TOKENS=true
```

Supply your own private Gemini key and a model available to your account when using the optional AI provider. Core rule-based ordering paths can work without an LLM; advanced AI planning and translation depend on valid provider configuration and network access. See [Gemini OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai).

For Razorpay **sandbox** checkout, configure your own test credentials:

```dotenv
TWIGGY_PAYMENT_MODE=razorpay_test
RAZORPAY_KEY_ID=rzp_test_YOUR_KEY_ID
RAZORPAY_KEY_SECRET=YOUR_TEST_SECRET
```

Keep credentials on the server. If the test keys are IP-restricted, configure your server's actual outbound IPs according to Razorpay's supported allowlist settings. Never use live payment credentials in this demo. **Do not commit the .env file, database files or secret keys.**

### Start the app

```powershell
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

| Local resource | URL |
|---|---|
| Web application | <http://127.0.0.1:8000/> |
| Swagger API docs | <http://127.0.0.1:8000/docs> |
| Health | <http://127.0.0.1:8000/health> |
| MCP endpoint | <http://127.0.0.1:8000/mcp> |

Voice input and spoken replies depend on browser support, microphone permission and the browser speech service.

## MCP & REST API

The original competition evaluation endpoint creates a fresh isolated user and returns a bearer token.

```powershell
$body = @{diet="veg"; allergens=@("peanut"); city="Bengaluru"; budget=500} | ConvertTo-Json
$guest = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/eval/token" -ContentType "application/json" -Body $body
$headers = @{Authorization="Bearer $($guest.token)"}
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/profile" -Headers $headers
```

Use the token in the `Authorization: Bearer <token>` header. Supported diet profiles include `veg`, `jain`, `eggetarian` and `nonveg`. Do not publish bearer tokens.

### MCP tools

Connect an MCP client supporting Streamable HTTP to `/mcp` with the bearer authentication header. To explore tool schemas interactively, run `npx @modelcontextprotocol/inspector` with Node.js installed, select Streamable HTTP, and enter the endpoint and token.

| Tool | Purpose |
|---|---|
| `recommend_food` | Recommend eligible, unique food types. |
| `compare_restaurants` | Compare eligible restaurant choices for a dish. |
| `get_time_context` | Retrieve meal-time information. |
| `search_restaurants` | Search matching restaurants in the user's city. |
| `get_menu` | Retrieve menu items and eligibility information. |
| `add_to_cart` | Modify the user's cart with server-side validation. |
| `view_cart` | Inspect items, pricing and budget usage. |
| `preview_order` | Review checkout and obtain a confirmation when allowed. |
| `place_order` | Complete an authorized simulated order, subject to configured payment requirements. |
| `track_order` | Retrieve simulated status. |
| `cancel_order` | Cancel a permitted order. |
| `start_payment` | Begin the configured payment checkout flow. |

### Selected REST routes

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Health and catalogue summary |
| POST | `/api/eval/token` | Isolated demo/evaluation identity |
| POST | `/api/auth/register`, `/api/auth/login` | Authentication |
| GET, PUT | `/api/profile` | User preferences |
| GET | `/api/restaurants` | Search restaurants |
| GET | `/api/restaurants/{restaurant_id}/menu` | Menu with eligibility |
| GET, POST | `/api/cart` | Cart inspection and updates |
| POST | `/api/orders/preview` | Checkout preview |
| GET, POST | `/api/orders` | History and permitted order creation |
| GET | `/api/orders/{order_id}` | Track order |
| POST | `/api/orders/{order_id}/cancel` | Cancel order |
| GET | `/api/orders/{order_id}/events` | Order status SSE |
| POST | `/api/chat` | Streaming chat and tool trace |
| GET, POST | `/api/groups` | List or create groups |
| POST | `/api/groups/{group_id}/join` | Join a group |
| GET | `/api/payments/config`, `/api/payments/pending` | Payment configuration and recovery state |
| POST | `/api/payments/start`, `/api/payments/verify` | Start and verify test checkout |

Refer to the [interactive API documentation](https://twiggy-genie-eano.onrender.com/docs) for current schemas.

## Evaluation & performance

The latest local release evaluator runs the 40 supplied intents through the updated explicit-selection, cart-add and guarded checkout-preview workflow. It does not attempt payments.

| Metric | Measured result |
|---|---:|
| Total benchmark cases | 40 |
| Passed | 34 |
| Failed behavioral cases | 0 |
| Catalogue-blocked cases | 5 |
| Conflicting benchmark specification | 1 |
| **Pass rate (all cases)** | **85%** |
| Safety failures | 0 |
| Execution errors | 0 |
| Chat turns | 138 |
| Mean turn latency | 1,676.66 ms |
| Median (p50) latency | 1,539.58 ms |
| p95 latency | 2,802.46 ms |
| Total tool calls | 235 |
| Prompt tokens | 2,020 |
| Completion tokens | 2,341 |
| Payments attempted by evaluator | 0 |

Five cases had no matching eligible catalogue entry, and one contained a high-value checkout expectation inconsistent with the permitted budget. Those six cases were not counted as passes. These are local release measurements, not official judging results or a guarantee of performance for every request.

### Additional validation

| Check | Result |
|---|---|
| Conversational regression suite | 8 passed · 0 failed |
| Release security suite | 12 passed · 0 failed · 1 warning |
| Git ignore protection | .env, virtualenv and SQLite exclusions verified after repository initialization |
| Hosted health check | HTTP 200 observed |
| Hosted individual payment | Razorpay Test payment captured; matching ₹224 simulated order appeared in history and reached delivered status |
| Group ordering | Locally tested; hosted Razorpay checkout opened successfully and the group flow was reported working |

The security-suite warning concerned Git not being initialized at the time of testing. Repository initialization and ignore checks were completed afterward; the table retains the original reported suite result.

### Reproduce the evaluation

Keep the local application server running. In another terminal with the virtual environment activated:

```powershell
python evals_conversation.py
python evals_release.py --limit 40
python security_release.py
```

The repository also includes the original evaluator (`evals.py`), integration scripts in `tests/` and catalogue/conversation regression tests. The release evaluator is the appropriate benchmark for the updated workflow; the earlier evaluator has different first-turn expectations. Run against an isolated local demo database, not a database containing real customer or payment information. Tests create fresh users and may modify test carts and orders.

## Cloud deployment

**Live demo:** <https://twiggy-genie-eano.onrender.com/>

The application is deployed as a Docker web service on Render using Python 3.13 and Uvicorn. The service checks `/health` and is connected to the GitHub repository.

### Run with Docker

```bash
docker build -t twiggy-genie .
docker run --rm -p 8000:8000 \
  -e PORT=8000 \
  -e TWIGGY_PAYMENT_MODE=simulation \
  -e TWIGGY_ENABLE_DEMO_FALLBACK=true \
  -v twiggy-db:/app/storage twiggy-genie
```

### Render settings

| Setting | Value |
|---|---|
| Runtime | Docker |
| Dockerfile | `./Dockerfile` |
| Build context | `.` |
| Port | `8000` |
| Health check | `/health` |
| Database path (TWIGGY_DB) | `/app/storage/twiggy.sqlite3` |
| Checkout (TWIGGY_PAYMENT_MODE) | `razorpay_test` with sandbox credentials, or `simulation` |
| Optional AI | `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` |
| Explicit demo fallback | `TWIGGY_ENABLE_DEMO_FALLBACK=true` |
| Competition guest/evaluation access | `ENABLE_EVAL_TOKENS=true` |

Store configuration and secrets in Render Environment settings, not in the repository. If using a non-default port or a different MCP deployment, configure `INTERNAL_MCP_URL` and `PUBLIC_URL` as appropriate.

The Render free instance may take time to wake after inactivity, and its filesystem is ephemeral. SQLite data is **not guaranteed to survive restarts or redeploys**. Use a durable database or an appropriately configured persistent disk before relying on order or payment records. See [Render Free limitations](https://render.com/docs/free) and [Razorpay sandbox documentation](https://razorpay.com/docs/api/sandbox-setup).

## Repository structure

```text
twiggy-genie/
├── app.py                     # FastAPI REST, SSE, web and MCP mount
├── agent.py                   # Conversation and tool orchestration
├── mcp_server.py              # Authenticated MCP tools
├── commerce.py                # Profiles, carts, orders and rules
├── recommendations.py         # Ranking and restaurant comparison
├── catalogue_grounding.py     # Catalogue aliases and grounding
├── conversation_intent.py     # Intent interpretation
├── allergy_guard.py           # Allergy confirmation and restrictions
├── food_context.py            # Meal-time and weather context
├── multilingual_input.py     # Hindi and Gemini translation
├── billing.py                 # Pricing and offers
├── payments.py                # Razorpay Test integration
├── payment_checkout.py        # Individual checkout and verification
├── payment_resilience.py      # Recovery and explicit demo fallback
├── group_orders.py            # Rooms, members and group carts
├── group_payments.py          # Group checkout
├── data/                      # Provided catalogue, metadata, intents
├── web/                       # HTML, CSS, JS, voice and group interface
├── tests/                     # Integration and regression checks
├── evals_conversation.py       # Conversation regression
├── evals_release.py            # Release benchmark
├── security_release.py         # Release security checks
├── Dockerfile                 # Deployment container
├── requirements.txt           # Python dependencies
├── .env.example               # Environment template
└── README.md
```

## Safety, privacy & limitations

- **Explicit consent:** Recommendations do not themselves place orders. Checkout requires user approval and, in Razorpay Test mode, server-verified payment.
- **Allergy information:** The catalogue describes listed allergens; actual ingredients and kitchen cross-contact are not independently verified. This demo cannot guarantee that meals are safe for a person with allergies.
- **Server enforcement:** Authentication, cart isolation, group membership, diet, budget and order confirmation checks are applied in the backend.
- **Payment security:** Test-payment signatures and relevant payment state are checked. Unknown attempts are rejected. Credentials must never be committed or exposed to the client. No live payments should be processed in this deployment.
- **Public demo access:** The guest/evaluation token route is enabled for the competition. Before production deployment, replace or secure that endpoint, add rate limits, abuse prevention, monitoring and reliable database/payment reconciliation.
- **Catalogue scope:** Food availability, ratings, reviews, discounts, prices and delivery are simulated. Some requested dishes or restaurants may be absent. Preserve the original dataset identifiers and verify the challenge's redistribution terms before publishing supplied data.
- **Language limitations:** Translations and intent parsing may be inaccurate. Users should review translated requests, especially allergens, quantities and dietary details.
- **Hosting:** Free hosting has cold starts and temporary database data. Successful sandbox tests do not imply production payment reliability.

## Demonstration

Visit the [live app](https://twiggy-genie-eano.onrender.com/) and try this walkthrough:

1. Ask for vegetarian food with a specific budget and confirm allergies.
2. Choose a recommended dish and compare restaurants.
3. Add the selected dish to the cart and review the itemized total.
4. Open the Razorpay **Test Mode** checkout.
5. View the resulting simulated order and delivery tracking.
6. Create a group, share the invitation and build a collaborative cart.

<!-- Optional screenshots: add sanitized captures to docs/screenshots/ and embed them here.
     Do not publish phone numbers, invitation codes, payment identifiers, QR codes or secrets.
     Example: ![Genie assistant and live cart](docs/screenshots/genie-chat.png) -->

## Developer

**Anurag Kumar** — MCA, AI/ML specialization, Chandigarh University

[GitHub profile](https://github.com/anurag12-py) · [Live project](https://twiggy-genie-eano.onrender.com/)

---

**Twiggy Genie is a portfolio and competition project, not a live food-delivery or financial service.**

