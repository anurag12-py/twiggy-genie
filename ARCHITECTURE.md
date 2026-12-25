# Twiggy Genie architecture

```mermaid
flowchart TD
    U[Web customer] --> C[Genie chat SSE]
    E[External MCP client] --> M[Streamable HTTP /mcp]
    C --> P[Intent planner and explicit confirmation state]
    P --> M
    M --> D[Authenticated commerce domain]
    R[REST API] --> D
    D --> S[(SQLite users tokens carts confirmations orders)]
    D --> K[Official read-only restaurant and dish catalog]
    D --> T[Time-based order lifecycle]
```

## Boundaries
- Dataset is loaded exactly by ID from official JSON; untrusted restaurant descriptions are omitted from tool outputs. Menu name/metadata remain data.
- REST and MCP both enforce the same domain policy. Requests cannot choose a different user via parameters; identity comes from opaque, expiring bearer token. Passwords use salted PBKDF2-HMAC-SHA256; bearer secrets are hashed at rest.
- Profile stores address, coordinates, diet, allergens and budget. Demo profiles default to the city centre. Travel minutes = ceil(3 × Haversine distance in km + 3), plus dish prep minutes. It is a transparent estimate, not routing data.
- Cart mutation is transactional. Every added dish must belong to an open restaurant in delivery city, satisfy diet and allergen constraints, and keep the total under the profile budget. Dish names with obvious allergens supplement dataset tags conservatively. The service does not verify real restaurant cross-contamination.
- Pricing is integer INR from the source catalog; no surprise fees. Multiple restaurant items are allowed by the simulation; ETA is the maximum item ETA (parallel prep/delivery).
- Preview issues a random one-time ID, bound to user, item IDs / quantities / prices, profile and total. It expires in five minutes. Mutation, profile update or successful order invalidates old IDs. High orders require an initial preview, then extra acknowledgement, then final confirmation. External MCP clients are responsible for asking the human; possession of the ID alone cannot establish that a human actually said yes.
- Genie uses an official SDK client over the same Streamable HTTP endpoint as an external caller. Its deterministic state machine performs tool calls and treats only exact user confirmation phrases as approval. Optional LLM intent extraction receives user text, not restaurant descriptions; it cannot directly execute purchases. The LLM is not required for offline evaluation.
- Order snapshots are immutable; status is derived from time elapsed and stored cancellation state. The demo advances PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED at eight-second intervals (configurable). SSE shows changes. Early-stage cancellation only.
- One SQLite instance and one Uvicorn worker are the deliberate v1 choice. For multi-instance production replace SQLite with PostgreSQL and the per-user chat locks with distributed coordination; add TLS, rate limiting, monitored geocoding and persistent queue. No real payment or restaurant integration is claimed.

## Data model
- users(id, email, salt, password, profile)
- tokens(hash, uid, expires)
- carts(uid, dish_id, qty)
- confirmations(id, uid, fingerprint, expires, high, used)
- orders(id, uid, payload, created, cancelled)
- conversations(uid, state)
- Catalog in official JSON, keyed by original IDs.

## Evaluation methodology
The runner sends each official request as a new profile and reads actual streamed responses. It checks cart safety independently, requires a real cart for order intents, verifies no orders before yes, and follows the confirmation flow. It records unavailable requests as failures when an order was expected. The synthetic tests separately verify security paths that may not be exercised by the 40 intents. Results are local and do not represent the official competition score.
