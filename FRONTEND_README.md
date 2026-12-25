# Twiggy Genie — Interactive Frontend v2

This update contains only the frontend. It is compatible with the original Twiggy Genie v1 FastAPI/MCP API and database schema. It does not change your Python files, dataset, SQLite database, API credentials or evaluation script.

## Install on Windows

1. Stop Uvicorn with Ctrl+C.
2. Back up your existing `D:\Project\twiggy-genie\web` folder.
3. Extract this archive. Copy the complete `web` folder into `D:\Project\twiggy-genie`, replacing the existing web files. Do not replace the Python backend.
4. From the project root, run:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --reload
```

5. Open http://127.0.0.1:8000 and press Ctrl+F5 to refresh cached assets.

No additional npm or Python packages are required.

## Interactive features
- Genie: streaming natural language chat, MCP tool progress, quick prompt cards, approve or decline order, clear conversation.
- Discover: search by dish or restaurant name, cuisine selection, price/rating/ETA filters, restaurant menu dialog, eligible dish toggles, add to cart.
- Cart: current quantities, remove items via minus, total, budget usage and simulated delivery ETA.
- Checkout: fresh server-generated preview, extra acknowledgement for totals above INR 2,000, explicit final placement.
- Orders: historical entries, live simulated tracking with server-sent events, eligible cancellation.
- Preferences: six dataset cities, address/coordinates, diet, budget and allergens.
- Account: demo guest mode, login, signup and sign-out UI.
- Responsive desktop layout and mobile navigation with cart drawer.

All actual order/eligibility decisions are enforced by the original backend. The generated header food photograph is illustrative, not a picture of a dish in the catalogue. No live payments, real delivery, or live inventory are connected. LLM integration remains a separate task.

## Validation
Passed: JavaScript syntax, HTML parser and unique IDs, 69 referenced DOM IDs, static asset hosting through FastAPI, backend SSE chat & MCP preview/confirmation, restaurant filters and menu, cart add/quantity adjustment, manual checkout, order history, preference persistence. A full browser visual/interaction run could not be performed in the build environment because the Chromium binary was missing. Please open the app on your laptop for final UI checks.

## Suggested demo sequence
1. Set diet and allergens in Preferences and save.
2. Ask Genie for something spicy vegetarian under 300, with no peanuts, within 30 minutes.
3. Inspect MCP trace and live cart.
4. Approve the preview; track the order.
5. Open Discover, choose a cuisine, view a menu, and add an eligible dish.
6. Change quantities, review the cart, and place only after confirmation.
