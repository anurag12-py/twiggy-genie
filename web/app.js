"use strict";

const $ = id => document.getElementById(id);

const ui = {
    token: localStorage.getItem("twiggy-token"),
    signedIn: localStorage.getItem("twiggy-signed-in") === "yes",
    profile: null,
    cart: null,
    view: "genie",
    busy: false,
    mutation: false,
    authMode: "login",
    cuisine: "",
    menu: null,
    preview: null,
    chatApproval: null,
    trackingController: null,
    latestOrder: null,
    searchSequence: 0
};

const fmt = n => "₹" + Number(n || 0).toLocaleString("en-IN");

const diets = {
    veg: "Vegetarian",
    jain: "Jain",
    eggetarian: "Eggetarian",
    nonveg: "Non-vegetarian"
};

const allergyLabels = {
    peanut: "Peanuts",
    dairy: "Dairy",
    gluten: "Gluten",
    egg: "Egg",
    tree_nut: "Tree nuts",
    shellfish: "Shellfish",
    soy: "Soy"
};

const stageNames = [
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED"
];

const cuisineIcons = {
    "North Indian": "🍛",
    "South Indian": "🥘",
    "Chinese": "🥢",
    "Street Food": "🌮",
    "Healthy": "🥗",
    "Biryani": "🍚",
    "Desserts": "🍮",
    "Seafood": "🐟"
};

const humanStatus = s =>
    String(s || "")
        .replaceAll("_", " ")
        .toLowerCase()
        .replace(/^./, m => m.toUpperCase());

function node(tag, cls, txt) {
    const n = document.createElement(tag);

    if (cls) n.className = cls;
    if (txt !== undefined) n.textContent = txt;

    return n;
}

function button(txt, cls, cb) {
    const b = node("button", cls, txt);
    b.type = "button";
    b.addEventListener("click", cb);
    return b;
}

// ==========================================
// NOTIFICATIONS AND API CONNECTION
// ==========================================

let toastTimer;

function toast(text, error = false) {
    clearTimeout(toastTimer);

    const t = $("toast");

    t.textContent = text;
    t.className = "toast" + (error ? " error" : "");
    t.hidden = false;

    toastTimer = setTimeout(
        () => t.hidden = true,
        error ? 6500 : 3400
    );
}

function status(online) {
    $("connection").className =
        "connection " + (online ? "online" : "offline");

    $("connection").innerHTML = "<i></i>";

    $("connection").append(
        document.createTextNode(
            online ? " Backend connected" : " Backend unavailable"
        )
    );
}

function setDialog(id, open) {
    const d = $(id);

    if (open && !d.open) d.showModal();
    else if (!open && d.open) d.close();
}

function authHeaders() {
    return ui.token
        ? { Authorization: "Bearer " + ui.token }
        : {};
}

async function api(path, options = {}) {
    const response = await fetch(path, {
        ...options,
        headers: {
            "Content-Type": "application/json",
            ...authHeaders(),
            ...options.headers
        }
    });

    let data;

    try {
        data = await response.json();
    } catch {
        data = {
            detail: "Unexpected server response (" +
                response.status + ")"
        };
    }

    if (!response.ok) {
        const msg = typeof data.detail === "string"
            ? data.detail
            : JSON.stringify(data.detail || data);

        throw Error(msg);
    }

    return data;
}

// ==========================================
// STREAMING API
// ==========================================

async function stream(path, options, onEvent) {
    const response = await fetch(path, {
        ...options,
        headers: {
            "Content-Type": "application/json",
            ...authHeaders(),
            ...options.headers
        }
    });

    if (!response.ok) {
        let msg = "Request failed (" + response.status + ")";

        try {
            const d = await response.json();

            if (typeof d.detail === "string") {
                msg = d.detail;
            }
        } catch {}

        throw Error(msg);
    }

    if (!response.body) {
        throw Error("Stream unavailable");
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();

    let buffer = "";

    function consume(frame) {
        for (const line of frame.split("\n")) {
            if (line.startsWith("data: ")) {
                onEvent(JSON.parse(line.slice(6)));
            }
        }
    }

    try {
        while (true) {
            const read = await reader.read();

            if (read.done) break;

            buffer += decoder.decode(
                read.value,
                { stream: true }
            );

            let pos;

            while ((pos = buffer.indexOf("\n\n")) !== -1) {
                const frame = buffer.slice(0, pos);
                buffer = buffer.slice(pos + 2);

                consume(frame);
            }
        }

        buffer += decoder.decode();

        if (buffer.trim()) consume(buffer);

    } finally {
        reader.releaseLock();
    }
}

// ==========================================
// USER PROFILE
// ==========================================

function profileFromForm() {
    const p = {
        city: $("city").value,
        address: $("address").value.trim(),
        diet: $("diet").value,
        budget: Number($("budget").value),
        allergens: [
            ...$("allergens").querySelectorAll("input:checked")
        ].map(x => x.value)
    };

    const lat = $("lat").value;
    const lng = $("lng").value;

    if ((lat && !lng) || (!lat && lng)) {
        throw Error("Provide both latitude and longitude");
    }

    if (lat && lng) {
        p.lat = Number(lat);
        p.lng = Number(lng);
    }

    return p;
}

function showProfile(profile) {
    ui.profile = profile;

    for (const id of [
        "city",
        "address",
        "diet",
        "budget",
        "lat",
        "lng"
    ]) {
        $(id).value = profile[id] ?? "";
    }

    $("allergens")
        .querySelectorAll("input")
        .forEach(x => {
            x.checked = (profile.allergens || []).includes(x.value);
        });

    $("headerCity").textContent = profile.city;

    $("sideDiet").textContent =
        diets[profile.diet] || profile.diet;

    $("sideBudget").textContent = fmt(profile.budget);

    $("sideAllergens").textContent =
        (profile.allergens || [])
            .map(x => allergyLabels[x] || x)
            .join(", ") || "None selected";

    if (ui.cart) renderCart(ui.cart);
}

// ==========================================
// ACCOUNT MANAGEMENT
// ==========================================

function updateAccount() {
    const signed = ui.signedIn;

    $("accountAvatar").textContent = signed ? "U" : "G";

    $("accountLabel").textContent =
        signed ? "Account" : "Guest";

    $("signedInPanel").hidden = !signed;
    $("accountForm").hidden = signed;

    $("accountTitle").textContent = signed
        ? "My account"
        : ui.authMode === "login"
            ? "Sign in"
            : "Create account";

    $("toggleAuth").textContent =
        ui.authMode === "login"
            ? "Create an account"
            : "Already have an account? Sign in";
}

function stopTracking() {
    ui.trackingController?.abort();

    ui.trackingController = null;
    ui.latestOrder = null;

    $("tracking").replaceChildren(
        node("p", "muted", "No active order yet.")
    );
}

function clearVisual() {
    $("messages").replaceChildren();
    $("welcome").hidden = false;

    ui.chatApproval = null;
    ui.preview = null;
}

async function useToken(token, signedIn) {
    ui.token = token;
    ui.signedIn = signedIn;

    localStorage.setItem("twiggy-token", token);

    localStorage.setItem(
        "twiggy-signed-in",
        signedIn ? "yes" : "no"
    );

    stopTracking();
    clearVisual();
    updateAccount();

    showProfile(await api("/api/profile"));
    renderCart(await api("/api/cart"));

    status(true);

    await loadLatest();
}

async function createGuest() {
    const p = {
        city: "Bengaluru",
        diet: "veg",
        allergens: [],
        budget: 500
    };

    const result = await api("/api/eval/token", {
        method: "POST",
        body: JSON.stringify(p)
    });

    await useToken(result.token, false);
}

async function init() {
    try {
        await api("/health");

        status(true);

        if (ui.token) {
            try {
                showProfile(await api("/api/profile"));
                renderCart(await api("/api/cart"));

                updateAccount();

                await loadLatest();

            } catch {
                ui.token = null;

                localStorage.removeItem("twiggy-token");
                localStorage.removeItem("twiggy-signed-in");

                await createGuest();
            }
        } else {
            await createGuest();
        }

    } catch (e) {
        status(false);

        toast(
            "Unable to start guest session: " + e.message,
            true
        );

        updateAccount();
    }
}

// ==========================================
// NAVIGATION
// ==========================================

function openCart(open) {
    $("cartPanel").classList.toggle("open", open);
    $("scrim").hidden = !open;

    document.body.classList.toggle("cart-open", open);
}

function setView(name) {
    const views = [
        "genie",
        "discover",
        "orders",
        "preferences"
    ];

    if (!views.includes(name)) return;

    ui.view = name;

    for (const v of views) {
        $(v + "View").hidden = v !== name;
    }

    document.querySelectorAll(
        ".nav[data-view], .mobile-nav [data-view]"
    ).forEach(b => {
        b.classList.toggle(
            "active",
            b.dataset.view === name
        );

        if (b.dataset.view === name) {
            b.setAttribute("aria-current", "page");
        } else {
            b.removeAttribute("aria-current");
        }
    });

    if (name === "discover") loadRestaurants();
    if (name === "orders") loadOrders();

    if (name === "preferences" && ui.profile) {
        showProfile(ui.profile);
    }

    if (name === "genie") scrollChat();

    openCart(false);
}

// ==========================================
// CART MANAGEMENT
// ==========================================

function renderCart(cart) {
    if (!cart) return;

    ui.cart = cart;

    const count = cart.items.reduce(
        (s, x) => s + x.quantity,
        0
    );

    const list = $("cartItems");

    list.replaceChildren();

    $("count").textContent = count;
    $("mobileCount").textContent = count;

    $("subtotal").textContent =
        $("total").textContent = fmt(cart.total);

    $("eta").textContent = cart.eta_minutes
        ? cart.eta_minutes + " min"
        : "—";

    const budget =
        cart.budget || ui.profile?.budget || 500;

    const pct = Math.min(
        100,
        Math.round(cart.total / budget * 100)
    );

    $("budgetUsage").textContent =
        fmt(cart.total) + " / " + fmt(budget);

    $("budgetRemaining").textContent =
        fmt(Math.max(0, budget - cart.total)) + " remaining";

    $("budgetFill").style.width = pct + "%";

    $("budgetFill").parentElement.setAttribute(
        "aria-valuenow",
        String(pct)
    );

    if (!count) {
        const empty = node("div", "empty-state");

        empty.append(
            node("div", "empty-icon", "🛍️"),
            node("strong", "", "Your cart is empty"),
            node(
                "p",
                "",
                "Ask Genie for food recommendations and select your favourite dish."
            ),
            button(
                "Explore food →",
                "outline-button",
                () => setView("discover")
            )
        );

        list.append(empty);
    }

    for (const item of cart.items) {
        const row = node("article", "cart-item");

        row.append(
            node(
                "span",
                "food-letter",
                item.name[0].toUpperCase()
            )
        );

        const info = node("div", "cart-item-info");

        info.append(
            node("strong", "", item.name),
            node(
                "small",
                "",
                item.restaurant_name +
                " · " + item.eta_minutes + " min"
            )
        );

        const actions = node("div", "cart-item-actions");
        const quantity = node("div", "quantity");

        const minus = button(
            "−",
            "",
            () => setQuantity(item.id, item.quantity - 1)
        );

        const plus = button(
            "+",
            "",
            () => setQuantity(item.id, item.quantity + 1)
        );

        minus.setAttribute(
            "aria-label",
            "Decrease " + item.name
        );

        plus.setAttribute(
            "aria-label",
            "Increase " + item.name
        );

        minus.disabled = plus.disabled =
            ui.busy || ui.mutation;

        quantity.append(
            minus,
            node("span", "", item.quantity),
            plus
        );

        actions.append(
            quantity,
            node("strong", "", fmt(item.line_total))
        );

        info.append(actions);
        row.append(info);
        list.append(row);
    }

    $("checkout").disabled =
        !count || ui.busy || ui.mutation;

    $("checkout").firstChild.textContent =
        ui.chatApproval === "high_ack"
            ? "Review high-value order "
            : "Review order ";
}

function invalidateUI() {
    ui.chatApproval = null;
    ui.preview = null;

    document.querySelectorAll(".turn-actions")
        .forEach(n => n.remove());

    setDialog("checkoutDialog", false);
}

function guard() {
    if (ui.busy || ui.mutation) {
        toast("Please wait for the current request to finish.");
        return false;
    }

    if (!ui.token) {
        setDialog("accountDialog", true);
        return false;
    }

    return true;
}

async function setQuantity(id, quantity, replace = true) {
    if (!guard()) return;

    ui.mutation = true;

    renderCart(ui.cart);

    try {
        const cart = await api("/api/cart", {
            method: "POST",
            body: JSON.stringify({
                dish_id: id,
                quantity,
                replace
            })
        });

        invalidateUI();

        renderCart(cart);

        toast(
            quantity === 0
                ? "Item removed"
                : "Cart updated"
        );

        renderMenu();

    } catch (e) {
        toast(e.message, true);

    } finally {
        ui.mutation = false;

        renderCart(ui.cart);
        renderMenu();
    }
}

// ==========================================
// AI CHATBOT INTERFACE
// ==========================================

function scrollChat() {
    $("chatScroll").scrollTop =
        $("chatScroll").scrollHeight;
}

function makeTurn(text, isUser) {
    $("welcome").hidden = true;

    const turn = node(
        "div",
        "turn " + (
            isUser ? "user-turn" : "assistant-turn"
        )
    );

    const content = node("div", "message-content");

    let message;

    if (isUser) {
        message = node("div", "message-user", text);

        content.append(message);

    } else {
        turn.append(
            node("div", "message-avatar", "✳")
        );

        message = node(
            "div",
            "message-assistant",
            text
        );

        content.append(message);
    }

    turn.append(content);
    $("messages").append(turn);

    scrollChat();

    return { turn, content, message };
}

function setBusy(value) {
    ui.busy = value;

    $("send").disabled = value;

    $("chatStatus").textContent = value
        ? "Searching and checking your request…"
        : "Ready for your cravings";

    $("newChat").disabled = value;
    $("clearView").disabled = value;

    renderCart(ui.cart);
}

function makeTrace(turn) {
    const d = node("details", "trace-box");

    d.open = true;

    const summary = node(
        "summary",
        "",
        "MCP tool activity"
    );

    d.append(summary);
    turn.content.prepend(d);

    return {
        d,
        summary,
        rows: [],
        completed: 0
    };
}

// ==========================================
// NEW: FOOD RECOMMENDATION CARDS
// ==========================================

function renderRecommendations(turn, result) {
    const root = node(
        "div",
        "recommendation-list"
    );

    // Prefer structured recommendations from the backend.
    // Fall back to parsing the agent's numbered response.

    const options = Array.isArray(result.recommendations)
        ? result.recommendations
        : result.reply
            .split("\n")
            .map(line => {
                const m = line.match(
                    /^(\d+)\. (.+?) — ₹(\d+) \| ([\d.]+)\/5 \| (\d+) min$/
                );

                return m
                    ? {
                        option: Number(m[1]),
                        name: m[2],
                        price: Number(m[3]),
                        rating: Number(m[4]),
                        eta_minutes: Number(m[5])
                    }
                    : null;
            })
            .filter(Boolean);

    for (const [index, d] of options.entries()) {
        const card = node(
            "article",
            "menu-item recommendation-card"
        );

        const info = node(
            "div",
            "menu-item-info"
        );

        const actions = node(
            "div",
            "menu-item-price"
        );

        const details = [
            d.restaurant_name,
            d.rating != null ? "★ " + d.rating : null,
            d.eta_minutes != null
                ? d.eta_minutes + " min"
                : null
        ].filter(Boolean).join(" · ");

        info.append(
            node("h3", "", d.name),
            node("p", "", details)
        );

        // Explicit user selection is required.
        // Rendering a recommendation never modifies the cart.

        const addButton = button(
            "Add to cart",
            "primary-button",
            () => send(
                "Add option " + (d.option || index + 1)
            )
        );

        actions.append(
            node("strong", "", fmt(d.price)),
            addButton
        );

        card.append(
            node("span", "food-letter", d.name[0]),
            info,
            actions
        );

        root.append(card);
    }

    root.append(
        button(
            "Show more options",
            "outline-button",
            () => send("Show more options")
        )
    );

    turn.content.append(root);
}

// ==========================================
// NEW: RECOMMENDATION-FIRST CHAT FLOW
// ==========================================

async function send(text) {
    text = text.trim();

    if (!text || !guard()) return;

    setView("genie");
    invalidateUI();

    // Disable older recommendation buttons to prevent
    // selection from an outdated recommendation list.

    document.querySelectorAll(
        ".recommendation-list button"
    ).forEach(b => b.disabled = true);

    setBusy(true);

    makeTurn(text, true);

    $("message").value = "";

    const turn = makeTurn("Thinking…", false);
    const trace = makeTrace(turn);

    let reply = "";
    let last = null;

    try {
        await stream(
            "/api/chat",
            {
                method: "POST",
                body: JSON.stringify({
                    message: text
                })
            },
            event => {

                // MCP tool started.

                if (event.type === "tool_start") {
                    const line = node(
                        "div",
                        "trace-row"
                    );

                    const dot = node("i");

                    line.append(
                        dot,
                        node(
                            "span",
                            "",
                            event.name + " · running"
                        )
                    );

                    trace.d.append(line);

                    trace.rows.push({
                        name: event.name,
                        line,
                        finished: false
                    });

                    trace.summary.textContent =
                        "MCP tools · " +
                        trace.completed + "/" +
                        trace.rows.length + " complete";
                }

                // MCP tool completed.

                if (event.type === "tool_end") {
                    const x = trace.rows.find(
                        x => x.name === event.name &&
                            !x.finished
                    );

                    if (x) {
                        x.finished = true;

                        x.line.classList.add(
                            event.ok ? "done" : "bad"
                        );

                        x.line.lastChild.textContent =
                            (event.ok ? "✓ " : "✕ ") +
                            event.name + " · " +
                            event.summary;

                        trace.completed++;

                        trace.summary.textContent =
                            "MCP tools · " +
                            trace.completed + "/" +
                            trace.rows.length + " complete";
                    }
                }

                // Streaming chatbot response.

                if (event.type === "delta") {
                    reply += event.text;

                    turn.message.textContent = reply;
                }

                if (event.type === "error") {
                    throw Error(event.message);
                }

                // Final chatbot response.

                if (event.type === "done") {
                    last = event.result;

                    turn.message.textContent = last.reply;

                    trace.d.open = false;

                    trace.summary.textContent =
                        trace.rows.length +
                        " MCP tool calls · " +
                        last.latency_ms + " ms";

                    renderCart(last.cart);

                    // Recommendation only.
                    // No automatic cart modification.

                    if (last.action === "recommend") {
                        renderRecommendations(turn, last);
                    }

                    // Cart changed after explicit request.

                    if (last.action === "cart_updated") {
                        const actions = node(
                            "div",
                            "turn-actions"
                        );

                        actions.append(
                            button(
                                "Checkout",
                                "primary-button",
                                () => send("checkout")
                            ),
                            button(
                                "Show more options",
                                "outline-button",
                                () => send("Show more options")
                            )
                        );

                        turn.content.append(actions);
                    }

                    // Order confirmation flow.

                    ui.chatApproval = [
                        "preview",
                        "high_ack"
                    ].includes(last.action)
                        ? last.action
                        : null;

                    if (ui.chatApproval) {
                        const actions = node(
                            "div",
                            "turn-actions"
                        );

                        actions.append(
                            button(
                                ui.chatApproval === "high_ack"
                                    ? "Approve high total"
                                    : "Confirm order",
                                "primary-button",
                                () => send("yes")
                            ),
                            button(
                                "Not now",
                                "outline-button",
                                () => send("no")
                            )
                        );

                        turn.content.append(actions);
                    }

                    // Track successfully placed order.

                    if (
                        last.order?.order_id &&
                        last.action === "placed"
                    ) {
                        track(last.order.order_id);

                        toast("Order placed successfully.");
                    }
                }

                scrollChat();
            }
        );

        if (!last) {
            throw Error(
                "Response stream ended before completion"
            );
        }

    } catch (e) {
        turn.message.textContent =
            "I couldn't complete that request: " + e.message;

        toast(e.message, true);

        try {
            renderCart(await api("/api/cart"));
        } catch {}

    } finally {
        setBusy(false);

        $("message").focus();

        scrollChat();
    }
}

// ==========================================
// RESTAURANT DISCOVERY
// ==========================================

function initCuisines() {
    for (const name of Object.keys(cuisineIcons)) {
        const b = button(
            cuisineIcons[name] + " " + name,
            "chip",
            () => selectCuisine(name)
        );

        b.dataset.cuisine = name;

        $("cuisines").append(b);
    }

    $("cuisines").firstElementChild.addEventListener(
        "click",
        () => selectCuisine("")
    );
}

function selectCuisine(name) {
    ui.cuisine = name;

    $("cuisines")
        .querySelectorAll("button")
        .forEach(b => {
            b.classList.toggle(
                "active",
                b.dataset.cuisine === name
            );
        });

    loadRestaurants();
}

function searchParams() {
    const params = new URLSearchParams({
        limit: "25"
    });

    if (ui.cuisine) {
        params.set("cuisine", ui.cuisine);
    }

    const q = $("searchQuery").value.trim();

    if (q) params.set("query", q);

    for (const [id, param] of [
        ["filterPrice", "max_price"],
        ["filterEta", "max_eta_minutes"],
        ["filterRating", "min_rating"]
    ]) {
        if ($(id).value) {
            params.set(param, $(id).value);
        }
    }

    return params;
}

async function loadRestaurants() {
    const list = $("restaurantGrid");
    const seq = ++ui.searchSequence;

    list.replaceChildren(
        node(
            "div",
            "loading full-span",
            "Finding eligible restaurants…"
        )
    );

    $("resultCount").textContent = "";

    if (!ui.token) {
        list.replaceChildren(
            node(
                "p",
                "muted full-span",
                "Please connect or sign in first."
            )
        );

        return;
    }

    try {
        const params = searchParams();

        let { restaurants } = await api(
            "/api/restaurants?" + params
        );

        if (!restaurants.length && params.has("query")) {
            const q = params.get("query");

            params.delete("query");
            params.set("restaurant_name", q);

            ({ restaurants } = await api(
                "/api/restaurants?" + params
            ));
        }

        if (seq !== ui.searchSequence) return;

        list.replaceChildren();

        $("resultCount").textContent =
            restaurants.length + " found";

        $("resultTitle").textContent = ui.profile
            ? "Restaurants in " + ui.profile.city
            : "Restaurants";

        if (!restaurants.length) {
            const empty = node(
                "div",
                "empty-state full-span"
            );

            empty.append(
                node("strong", "", "No matching restaurant"),
                node(
                    "p",
                    "",
                    "Try another cuisine, price or delivery filter. Your diet and allergies stay protected."
                )
            );

            list.append(empty);

            return;
        }

        for (const [idx, r] of restaurants.entries()) {
            const card = node(
                "article",
                "restaurant-card"
            );

            const art = node(
                "div",
                "restaurant-art " +
                (
                    idx % 3 === 1
                        ? "green-art"
                        : idx % 3 === 2
                            ? "rose-art"
                            : ""
                )
            );

            art.append(
                node("span", "rest-logo", r.cuisine),
                node(
                    "span",
                    "cuisine-symbol",
                    cuisineIcons[r.cuisine] || "🍽️"
                )
            );

            const info = node(
                "div",
                "restaurant-info"
            );

            info.append(node("h3", "", r.name));

            const meta = node("div", "rest-meta");

            meta.append(
                node(
                    "span",
                    "rating",
                    "★ " + r.rating.toFixed(1)
                ),
                node(
                    "span",
                    "",
                    "· " + r.eta_minutes + " min"
                ),
                node(
                    "span",
                    "",
                    "· From " + fmt(r.min_price)
                )
            );

            info.append(
                meta,
                node(
                    "p",
                    "rest-food",
                    r.matching_dishes
                        .slice(0, 2)
                        .map(d => d.name)
                        .join(" · ")
                ),
                button(
                    "View menu →",
                    "outline-button",
                    () => openMenu(r.id)
                )
            );

            card.append(art, info);
            list.append(card);
        }

    } catch (e) {
        if (seq === ui.searchSequence) {
            list.replaceChildren(
                node(
                    "p",
                    "error-text full-span",
                    e.message
                )
            );
        }
    }
}

// ==========================================
// RESTAURANT MENU
// ==========================================

async function openMenu(id) {
    if (!ui.token) {
        setDialog("accountDialog", true);
        return;
    }

    ui.menu = null;

    $("menuTitle").textContent = "Loading menu…";
    $("menuCuisine").textContent = "MENU";
    $("menuMeta").textContent = "";

    $("menuList").replaceChildren(
        node("div", "loading", "Fetching restaurant menu")
    );

    $("eligibleOnly").checked = true;

    setDialog("menuDialog", true);

    try {
        ui.menu = await api(
            "/api/restaurants/" +
            encodeURIComponent(id) +
            "/menu"
        );

        renderMenu();

    } catch (e) {
        $("menuList").replaceChildren(
            node("p", "error-text", e.message)
        );

        toast(e.message, true);
    }
}

function renderMenu() {
    if (!ui.menu) return;

    const { restaurant: r, dishes } = ui.menu;

    $("menuTitle").textContent = r.name;
    $("menuCuisine").textContent = r.cuisine;

    $("menuMeta").textContent =
        "★ " + r.rating.toFixed(1) +
        " · " + r.city +
        " · " + (r.is_open ? "Open" : "Closed");

    const list = $("menuList");

    list.replaceChildren();

    let count = 0;

    for (const d of dishes) {
        if ($("eligibleOnly").checked && !d.eligible) {
            continue;
        }

        count++;

        const row = node(
            "div",
            "menu-item" +
            (d.eligible ? "" : " ineligible")
        );

        const info = node("div", "menu-item-info");
        const price = node("div", "menu-item-price");

        const diet = d.veg_type === "veg"
            ? "Vegetarian"
            : d.veg_type === "egg"
                ? "Egg"
                : "Non-veg";

        info.append(
            node("h3", "", d.name),
            node(
                "p",
                "",
                diet +
                (d.jain_friendly ? " · Jain-friendly" : "") +
                " · " + d.eta_minutes + " min" +
                " · Spice " + d.spice_level + "/5"
            ),
            node(
                "p",
                "",
                d.allergens.length
                    ? "Listed allergens: " +
                    d.allergens
                        .map(x => allergyLabels[x] || x)
                        .join(", ")
                    : "No listed allergens"
            )
        );

        price.append(
            node("strong", "", fmt(d.price))
        );

        const b = button(
            d.eligible ? "Add +" : "Not eligible",
            d.eligible
                ? "primary-button"
                : "outline-button",
            () => setQuantity(d.id, 1, false)
        );

        b.disabled =
            !d.eligible || ui.busy || ui.mutation;

        price.append(b);

        row.append(
            node("span", "food-letter", d.name[0]),
            info,
            price
        );

        list.append(row);
    }

    if (!count) {
        list.append(
            node(
                "p",
                "muted",
                "No eligible dishes for your profile."
            )
        );
    }
}

// ==========================================
// CHECKOUT AND ORDER CONFIRMATION
// ==========================================

function renderPreview(p) {
    ui.preview = p;

    $("checkoutTitle").textContent =
        p.requires_high_total_ack
            ? "High-value order"
            : "Review your order";

    const root = $("previewContent");

    root.replaceChildren();

    for (const i of p.cart.items) {
        const row = node("div", "preview-item");

        row.append(
            node("span", "", i.quantity + " × " + i.name),
            node("strong", "", fmt(i.line_total))
        );

        root.append(row);
    }

    const total = node("div", "preview-total");

    total.append(
        node("span", "", "Total"),
        node("span", "", fmt(p.cart.total))
    );

    root.append(
        total,
        node(
            "div",
            "preview-info",
            "ETA: " + p.cart.eta_minutes +
            " min (simulated) · " +
            (p.address || ui.profile?.address || "City centre")
        )
    );

    if (p.requires_high_total_ack) {
        root.append(
            node(
                "div",
                "preview-alert",
                "This order is above ₹2,000. Approve the high total, then review and confirm separately."
            )
        );
    }

    $("approveOrder").textContent =
        p.requires_high_total_ack
            ? "Approve high total"
            : "Confirm and place order";

    $("approveOrder").disabled = false;
    $("checkoutNote").textContent = "";

    renderCart(p.cart);
}

async function checkout() {
    if (!guard() || !ui.cart?.items.length) return;

    ui.mutation = true;

    renderCart(ui.cart);

    try {
        const p = await api("/api/orders/preview", {
            method: "POST",
            body: JSON.stringify({
                acknowledge_high_total: false
            })
        });

        invalidateUI();

        renderPreview(p);

        setDialog("checkoutDialog", true);

    } catch (e) {
        toast(e.message, true);
        try {
            const options=await api("/api/payments/options");
            if(["creating","creation_unknown"].includes(options.pending_status)){
                invalidateUI();
                $("checkoutTitle").textContent="Recover existing test payment";
                $("previewContent").replaceChildren(
                    node("p","muted","The previous receipt is unresolved. Do not create another payment."),
                    button("Check existing Razorpay receipt","primary-button full",async()=>{
                        if(!guard()) return;
                        ui.mutation=true;
                        try {
                            await api("/api/payments/recover-creation",{method:"POST"});
                            toast("Existing gateway order recovered. Review to resume.");
                            setDialog("checkoutDialog",false);
                        } catch(error) {toast(error.message,true);}
                        finally {ui.mutation=false;}
                    })
                );
                $("approveOrder").disabled=true;
                $("checkoutNote").textContent="";
                setDialog("checkoutDialog",true);
            }
        } catch (_) {}

    } finally {
        ui.mutation = false;

        renderCart(ui.cart);
    }
}

async function approveOrder() {
    if (!guard() || !ui.preview) return;

    ui.mutation = true;

    $("approveOrder").disabled = true;

    renderCart(ui.cart);

    try {
        if (ui.preview.requires_high_total_ack) {
            const p = await api("/api/orders/preview", {
                method: "POST",
                body: JSON.stringify({
                    acknowledge_high_total: true
                })
            });

            renderPreview(p);

        } else {
            const order = await api("/api/orders", {
                method: "POST",
                body: JSON.stringify({
                    confirmation_id:
                        ui.preview.confirmation_id
                })
            });

            invalidateUI();

            renderCart(await api("/api/cart"));

            openCart(false);

            track(order.order_id);

            setView("orders");

            toast("Order placed successfully.");
        }

    } catch (e) {
        $("checkoutNote").textContent = e.message;
        $("checkoutNote").className = "error-text";

        toast(e.message, true);

    } finally {
        ui.mutation = false;

        $("approveOrder").disabled = false;

        renderCart(ui.cart);
    }
}

// ==========================================
// ORDER TRACKING
// ==========================================

function showTracking(order) {
    ui.latestOrder = order;

    const target = $("tracking");

    target.replaceChildren(
        node("div", "track-title", order.order_id)
    );

    if (order.payment_status === "NOT_COLLECTED") {
        target.append(node("p", "muted", "Competition demo · No payment collected"));
    }

    if (order.status === "CANCELLED") {
        target.append(
            node("p", "muted", "Order cancelled.")
        );

    } else {
        const steps = node("div", "steps");

        const current = stageNames.indexOf(order.status);

        for (const [i, s] of stageNames.entries()) {
            const row = node(
                "div",
                "step" +
                (i <= current ? " done" : "") +
                (i === current ? " current" : "")
            );

            row.append(
                node("i"),
                node("span", "", humanStatus(s))
            );

            steps.append(row);
        }

        target.append(steps);
    }
}

async function track(id) {
    ui.trackingController?.abort();

    const ctl = new AbortController();

    ui.trackingController = ctl;

    try {
        const order = await api(
            "/api/orders/" + encodeURIComponent(id)
        );

        if (ctl.signal.aborted) return;

        showTracking(order);

        if (["CANCELLED", "DELIVERED"].includes(order.status)) {
            return;
        }

        await stream(
            "/api/orders/" +
            encodeURIComponent(id) +
            "/events",
            { signal: ctl.signal },
            item => {
                showTracking(item);

                if (ui.view === "orders") {
                    loadOrders();
                }
            }
        );

    } catch (e) {
        if (e.name !== "AbortError") {
            $("tracking").replaceChildren(
                node(
                    "p",
                    "error-text",
                    "Tracking unavailable: " + e.message
                )
            );
        }
    }
}

async function loadLatest() {
    try {
        const result = await api("/api/orders");

        if (result[0]) {
            track(result[0].order_id);
        }
    } catch {}
}

// ==========================================
// ORDER HISTORY
// ==========================================

async function loadOrders() {
    const root = $("orderList");

    if (!ui.token) {
        root.replaceChildren(
            node("p", "muted", "Sign in to view your orders.")
        );

        return;
    }

    if (!root.children.length) {
        root.replaceChildren(
            node("div", "loading", "Loading your orders…")
        );
    }

    try {
        const orders = await api("/api/orders");

        root.replaceChildren();

        if (!orders.length) {
            const empty = node("div", "empty-state");

            empty.append(
                node("div", "empty-icon", "◷"),
                node("strong", "", "No orders yet"),
                node(
                    "p",
                    "",
                    "Find a meal with Genie or discover a restaurant."
                ),
                button(
                    "Find food",
                    "outline-button",
                    () => setView("discover")
                )
            );

            root.append(empty);
        }

        for (const o of orders) {
            const card = node("article", "order-card");
            const top = node("div", "order-top");
            const left = node("div");

            const st = node(
                "span",
                "order-status" +
                (o.status === "CANCELLED" ? " cancelled" : ""),
                humanStatus(o.status)
            );

            left.append(
                node(
                    "h3",
                    "",
                    o.items.map(x => x.name).join(", ")
                ),
                node(
                    "div",
                    "order-date",
                    new Date(
                        o.created_at * 1000
                    ).toLocaleString() +
                    " · " + o.order_id
                )
            );

            if(o.payment_status === "NOT_COLLECTED"){
                left.append(node("div","order-date","Competition demo · No payment collected"));
            }

            top.append(left, st);

            const actions = node("div", "order-actions");
            const btns = node("div", "order-buttons");

            btns.append(
                button(
                    "Track order",
                    "outline-button",
                    () => {
                        track(o.order_id);

                        if (innerWidth <= 930) {
                            openCart(true);
                        } else {
                            toast("Tracking selected order");
                        }
                    }
                )
            );

            if (![
                "OUT_FOR_DELIVERY",
                "DELIVERED",
                "CANCELLED"
            ].includes(o.status)) {
                btns.append(
                    button(
                        "Cancel",
                        "cancel-button",
                        () => cancelOrder(o.order_id)
                    )
                );
            }

            actions.append(
                node("strong", "", fmt(o.total)),
                btns
            );

            card.append(
                top,
                node(
                    "p",
                    "order-items",
                    o.items
                        .map(x => x.quantity + " × " + x.name)
                        .join(" · ")
                ),
                actions
            );

            root.append(card);
        }

    } catch (e) {
        root.replaceChildren(
            node("p", "error-text", e.message)
        );
    }
}

async function cancelOrder(id) {
    if (
        !guard() ||
        !confirm("Cancel this simulated order?")
    ) {
        return;
    }

    ui.mutation = true;

    try {
        await api(
            "/api/orders/" +
            encodeURIComponent(id) +
            "/cancel",
            { method: "POST" }
        );

        await loadOrders();

        track(id);

        toast("Order cancelled.");

    } catch (e) {
        toast(e.message, true);

    } finally {
        ui.mutation = false;
    }
}

// ==========================================
// SAVE USER PREFERENCES
// ==========================================

async function saveProfile(e) {
    e.preventDefault();

    if (!guard()) return;

    try {
        const p = profileFromForm();

        if (
            ui.cart?.items.length &&
            !confirm(
                "Saving preferences will clear your cart. Continue?"
            )
        ) {
            return;
        }

        ui.mutation = true;

        showProfile(
            await api("/api/profile", {
                method: "PUT",
                body: JSON.stringify(p)
            })
        );

        invalidateUI();

        // Old recommendations may no longer match
        // the user's updated dietary preferences.

        document.querySelectorAll(
            ".recommendation-list button"
        ).forEach(b => b.disabled = true);

        renderCart(await api("/api/cart"));

        $("profileNote").textContent =
            "Preferences saved successfully.";

        $("profileNote").className = "";

        toast("Preferences saved.");

    } catch (e) {
        $("profileNote").textContent = e.message;
        $("profileNote").className = "error-text";

    } finally {
        ui.mutation = false;

        renderCart(ui.cart);
    }
}

// ==========================================
// LOGIN AND REGISTRATION
// ==========================================

async function auth(e) {
    e.preventDefault();

    if (ui.busy || ui.mutation) return;

    ui.mutation = true;

    try {
        const body = {
            email: $("email").value,
            password: $("password").value
        };

        if (ui.authMode === "register") {
            body.profile = ui.profile || profileFromForm();
        }

        const result = await api(
            "/api/auth/" + ui.authMode,
            {
                method: "POST",
                body: JSON.stringify(body)
            }
        );

        await useToken(result.token, true);

        $("password").value = "";

        setDialog("accountDialog", false);

        toast("Signed in successfully.");

        setView("genie");

    } catch (err) {
        $("authNote").textContent = err.message;
        $("authNote").className = "error-text";

    } finally {
        ui.mutation = false;

        renderCart(ui.cart);
    }
}

// ==========================================
// RESET CHAT
// ==========================================

async function resetChat() {
    if (!guard()) return;

    setDialog("resetDialog", false);

    setBusy(true);

    try {
        await stream(
            "/api/chat",
            {
                method: "POST",
                body: JSON.stringify({
                    message: "no"
                })
            },
            event => {
                if (event.type === "error") {
                    throw Error(event.message);
                }

                if (event.type === "done") {
                    renderCart(event.result.cart);
                }
            }
        );

        clearVisual();

        toast("Chat display cleared. Cart kept.");

    } catch (e) {
        toast(
            "Could not reset confirmation: " + e.message,
            true
        );

    } finally {
        setBusy(false);
    }
}

// ==========================================
// EVENT LISTENERS
// ==========================================

document.querySelectorAll("[data-view]")
    .forEach(b => {
        b.addEventListener(
            "click",
            () => setView(b.dataset.view)
        );
    });

document.querySelectorAll("[data-close]")
    .forEach(b => {
        b.addEventListener(
            "click",
            () => setDialog(b.dataset.close, false)
        );
    });

document.querySelectorAll("[data-prompt]")
    .forEach(b => {
        b.addEventListener(
            "click",
            () => send(b.dataset.prompt)
        );
    });

$("locationBtn").addEventListener(
    "click",
    () => setView("preferences")
);

$("cartToggle").addEventListener(
    "click",
    () => openCart(true)
);

$("cartClose").addEventListener(
    "click",
    () => openCart(false)
);

$("scrim").addEventListener(
    "click",
    () => openCart(false)
);

$("startChat").addEventListener(
    "click",
    () => $("message").focus()
);

$("chatForm").addEventListener("submit", e => {
    e.preventDefault();

    send($("message").value);
});

$("message").addEventListener("keydown", e => {
    if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();

        send($("message").value);
    }
});

$("searchForm").addEventListener("submit", e => {
    e.preventDefault();

    loadRestaurants();
});

for (const id of [
    "filterPrice",
    "filterEta",
    "filterRating"
]) {
    $(id).addEventListener("change", loadRestaurants);
}

$("eligibleOnly").addEventListener(
    "change",
    renderMenu
);

$("checkout").addEventListener(
    "click",
    checkout
);

$("approveOrder").addEventListener(
    "click",
    approveOrder
);

$("profileForm").addEventListener(
    "submit",
    saveProfile
);

$("city").addEventListener("change", () => {
    $("lat").value = "";
    $("lng").value = "";
    $("address").value = "";
});

$("accountBtn").addEventListener("click", () => {
    updateAccount();

    setDialog("accountDialog", true);
});

$("accountForm").addEventListener(
    "submit",
    auth
);

$("toggleAuth").addEventListener("click", () => {
    ui.authMode = ui.authMode === "login"
        ? "register"
        : "login";

    updateAccount();

    $("authNote").textContent = "";
});

$("signOut").addEventListener("click", async () => {
    if (!guard()) return;

    try {
        if (!confirm(
            "Sign out and start a fresh guest session?"
        )) {
            return;
        }

        ui.token = null;
        ui.signedIn = false;

        localStorage.removeItem("twiggy-token");
        localStorage.removeItem("twiggy-signed-in");

        await createGuest();

        setDialog("accountDialog", false);

        setView("genie");

    } catch (e) {
        toast(e.message, true);
    }
});

for (const id of ["newChat", "clearView"]) {
    $(id).addEventListener("click", () => {
        if (guard()) {
            setDialog("resetDialog", true);
        }
    });
}

$("resetConfirm").addEventListener(
    "click",
    resetChat
);

// ==========================================
// INITIALIZE APPLICATION
// ==========================================

initCuisines();
init();

/* TWIGGY_GENIE_V4_EXTENSION */

(function () {

    "use strict";

    // ==========================================
    // SHARED COMPONENTS
    // ==========================================

    function createPanel() {

        const panel = node(
            "div",
            "recommendation-list genie-v4-panel"
        );

        panel.style.display = "grid";
        panel.style.gap = "12px";
        panel.style.marginTop = "12px";

        return panel;
    }

    function disableOldOptions() {

        document.querySelectorAll(
            ".recommendation-list button, " +
            ".recommendation-list input"
        ).forEach(element => {

            element.disabled = true;
        });
    }

    function createCard() {

        const card = node(
            "article",
            "menu-item genie-v4-card"
        );

        card.style.padding = "14px";
        card.style.border = "1px solid rgba(128,128,128,.25)";
        card.style.borderRadius = "12px";

        return card;
    }

    function priceLine(label, value) {

        const row = node("div");

        row.style.display = "flex";
        row.style.justifyContent = "space-between";
        row.style.gap = "12px";

        row.append(
            node("span", "", label),
            node("strong", "", fmt(value))
        );

        return row;
    }


    // ==========================================
    // ALLERGY SELECTION
    // ==========================================

    function renderAllergyQuestion(turn, result) {

        const panel = createPanel();

        const heading = node(
            "h3",
            "",
            "Select your food allergies"
        );

        panel.append(heading);

        const options = result.allergy_options || [

            "Peanuts",
            "Dairy",
            "Gluten",
            "Eggs",
            "Tree nuts",
            "Soy",
            "Shellfish"
        ];

        const grid = node("div");

        grid.style.display = "grid";
        grid.style.gridTemplateColumns = "repeat(2, 1fr)";
        grid.style.gap = "8px";

        for (const allergy of options) {

            const label = node("label");

            label.style.display = "flex";
            label.style.alignItems = "center";
            label.style.gap = "8px";
            label.style.padding = "10px";
            label.style.border = "1px solid #8885";
            label.style.borderRadius = "8px";
            label.style.cursor = "pointer";

            const input = document.createElement(
                "input"
            );

            input.type = "checkbox";
            input.value = allergy.toLowerCase();

            input.addEventListener("change", () => {

                confirmButton.disabled = !grid.querySelector(
                    "input:checked"
                );
            });

            label.append(
                input,
                node("span", "", allergy)
            );

            grid.append(label);
        }

        const correctionRequired = (
            result.reply || ""
        ).toLowerCase().includes("correction:");

        const prefix = correctionRequired
            ? "Correction: "
            : "";

        const confirmButton = button(

            "Confirm allergies",

            "primary-button",

            () => {

                const selected = [
                    ...grid.querySelectorAll(
                        "input:checked"
                    )
                ].map(input => input.value);

                if (!selected.length) return;

                send(
                    prefix + selected.join(", ")
                );
            }
        );

        confirmButton.disabled = true;

        const noAllergyButton = button(

            result.active_allergens?.length
                ? "No additional allergies"
                : "No known allergies",

            "outline-button",

            () => send(
                prefix + "No additional allergies"
            )
        );

        panel.append(
            grid,
            confirmButton,
            noAllergyButton,

            node(
                "p",
                "muted",
                "Other allergy? Enter its name in the chat. " +
                "Actual ingredients and cross-contamination " +
                "cannot be verified from this demo catalogue."
            )
        );

        if (result.active_allergens?.length) {

            panel.append(
                node(
                    "p",
                    "muted",
                    "Active restrictions: " +
                    result.active_allergens.join(", ")
                )
            );
        }

        turn.content.append(panel);
    }


    // ==========================================
    // STAGE 1: FOOD RECOMMENDATIONS
    // ==========================================

    function renderFoodOptions(turn, result) {

        const panel = createPanel();

        panel.append(

            node(
                "h3",
                "",
                "Recommended dishes"
            ),

            node(
                "p",
                "muted",
                "Requested budget: " +
                fmt(result.request_budget)
            )
        );

        for (const [index, dish] of (
            result.recommendations || []
        ).entries()) {

            const card = createCard();

            const info = node(
                "div",
                "menu-item-info"
            );

            const diet = {
                veg: "Vegetarian",
                nonveg: "Non-vegetarian",
                egg: "Egg"
            }[dish.veg_type] || dish.veg_type;

            info.append(

                node("h3", "", dish.name),

                node(
                    "p",
                    "",
                    diet +
                    " · Spice " +
                    dish.spice_level +
                    "/5"
                ),

                node(
                    "p",
                    "",
                    dish.restaurant_count +
                    " matching restaurant(s)"
                ),

                node(
                    "p",
                    "",
                    "Food price from " +
                    fmt(dish.starting_price)
                ),

                node(
                    "strong",
                    "",
                    "Estimated total from " +
                    fmt(dish.estimated_total_from)
                )
            );

            const actions = node(
                "div",
                "menu-item-price"
            );

            actions.append(

                button(

                    "Choose dish",

                    "primary-button",

                    () => send(
                        "Choose dish " + (index + 1)
                    )
                )
            );

            card.append(

                node(
                    "span",
                    "food-letter",
                    dish.name[0]
                ),

                info,

                actions
            );

            panel.append(card);
        }

        if (!result.recommendations?.length) {

            panel.append(
                node(
                    "p",
                    "muted",
                    "No matching dishes."
                )
            );
        }

        panel.append(

            button(

                "Show more options",

                "outline-button",

                () => send("Show more options")
            )
        );

        panel.append(

            node(
                "p",
                "muted",
                "Choosing a dish will only compare restaurants. " +
                "Your cart will not change."
            )
        );

        turn.content.append(panel);
    }


    // ==========================================
    // STAGE 2: RESTAURANT COMPARISON
    // ==========================================

    function renderRestaurantOptions(
        turn,
        result
    ) {

        const panel = createPanel();

        panel.append(

            node(
                "h3",
                "",
                "Compare restaurants"
            ),

            node(
                "p",
                "muted",
                "Prices, reviews and offers are simulated."
            )
        );

        const sort = document.createElement(
            "select"
        );

        sort.style.padding = "10px";
        sort.style.borderRadius = "8px";
        sort.style.width = "100%";

        const sortOptions = [

            ["", "Sort restaurants"],

            [
                "Show cheapest restaurant",
                "Lowest estimated total"
            ],

            [
                "Show highest rating",
                "Highest rated"
            ],

            [
                "Show fastest restaurant",
                "Fastest delivery"
            ],

            [
                "Show best offers",
                "Best discount"
            ]
        ];

        for (const [value, label] of sortOptions) {

            const option = document.createElement(
                "option"
            );

            option.value = value;
            option.textContent = label;

            sort.append(option);
        }

        sort.addEventListener("change", () => {

            if (sort.value) {

                send(sort.value);
            }
        });

        panel.append(sort);

        for (const [index, restaurant] of (
            result.restaurants || []
        ).entries()) {

            const card = createCard();

            card.style.display = "block";

            const p = restaurant.pricing;

            card.append(

                node(
                    "h3",
                    "",
                    restaurant.restaurant_name
                ),

                node(
                    "p",
                    "",
                    restaurant.name
                ),

                node(
                    "p",
                    "",
                    "★ " +
                    restaurant.restaurant_rating +
                    " · " +
                    restaurant.review_count +
                    " simulated reviews"
                ),

                node(
                    "p",
                    "",
                    "Delivery: " +
                    restaurant.eta_minutes +
                    " min"
                )
            );

            const pricing = node("div");

            pricing.style.display = "grid";
            pricing.style.gap = "5px";
            pricing.style.margin = "12px 0";

            pricing.append(

                priceLine(
                    "Food subtotal",
                    p.subtotal
                ),

                priceLine(
                    "Delivery fee",
                    p.delivery_fee
                ),

                priceLine(
                    "Packaging fee",
                    p.packaging_fee
                )
            );

            if (p.discount > 0) {

                const discount = priceLine(
                    "Discount",
                    -p.discount
                );

                discount.style.color = "#16a34a";

                pricing.append(discount);
            }

            pricing.append(

                priceLine(
                    "Estimated total",
                    p.estimated_total
                )
            );

            card.append(pricing);

            if (p.coupon) {

                card.append(

                    node(
                        "p",
                        "",
                        "Applied in estimate: " +
                        p.coupon
                    )
                );
            }

            const offers = node("details");

            offers.append(
                node("summary", "", "Available offers")
            );

            for (const offer of (
                restaurant.offers || []
            )) {

                if (!offer.active) continue;

                offers.append(

                    node(
                        "p",
                        "",
                        offer.code +
                        " — " +
                        offer.discount_percent +
                        "% off, up to " +
                        fmt(offer.max_discount) +
                        ", minimum order " +
                        fmt(offer.min_order)
                    )
                );
            }

            const reviews = node("details");

            reviews.append(

                node(
                    "summary",
                    "",
                    "Sample customer reviews"
                )
            );

            for (const review of (
                restaurant.reviews || []
            )) {

                reviews.append(

                    node(
                        "p",
                        "",
                        "★ " +
                        review.rating +
                        "/5 — " +
                        review.comment
                    )
                );
            }

            card.append(offers, reviews);

            card.append(

                node(
                    "p",
                    "muted",

                    restaurant.allergens?.length

                        ? "Listed allergens: " +
                        restaurant.allergens.join(", ")

                        : "No allergens listed in the dataset."
                )
            );

            card.append(

                button(

                    "Choose restaurant",

                    "primary-button",

                    () => send(
                        "Choose restaurant " + (index + 1)
                    )
                )
            );

            panel.append(card);
        }

        if (!result.restaurants?.length) {

            panel.append(

                node(
                    "p",
                    "muted",
                    "No eligible matching restaurants."
                )
            );
        }

        panel.append(

            button(

                "Choose different food",

                "outline-button",

                () => send("Suggest different food")
            ),

            node(
                "p",
                "muted",
                "Estimated fees and discounts are not yet " +
                "connected to checkout billing."
            )
        );

        turn.content.append(panel);
    }


    // ==========================================
    // STAGE 3: USER SELECTION
    // ==========================================

    function renderSelectedRestaurant(
        turn,
        result
    ) {

        const selected = result.selected_restaurant;

        if (!selected) return;

        const panel = createPanel();

        const card = createCard();

        card.style.display = "block";

        card.append(

            node(
                "h3",
                "",
                "Your selection"
            ),

            node(
                "strong",
                "",
                selected.name
            ),

            node(
                "p",
                "",
                selected.restaurant_name
            ),

            node(
                "p",
                "",
                "Quantity: " +
                selected.pricing.quantity
            ),

            priceLine(

                "Estimated total",

                selected.pricing.estimated_total
            ),

            node(
                "p",
                "muted",
                "Your cart is unchanged. " +
                "Add the item only if you want to order it."
            ),

            button(

                "Add to cart",

                "primary-button",

                () => send("Add to cart")
            )
        );

        panel.append(card);

        turn.content.append(panel);
    }


    // ==========================================
    // RENDER AGENT RESPONSE
    // ==========================================

    function renderAgentResult(turn, result) {

        renderCart(result.cart);

        switch (result.action) {

            case "allergy_question":

                renderAllergyQuestion(
                    turn,
                    result
                );

                break;


            case "recommend":

                renderFoodOptions(
                    turn,
                    result
                );

                break;


            case "compare_restaurants":

                renderRestaurantOptions(
                    turn,
                    result
                );

                break;


            case "restaurant_selected":

                renderSelectedRestaurant(
                    turn,
                    result
                );

                break;


            case "cart_updated": {

                const actions = createPanel();

                actions.append(

                    button(

                        "Review order",

                        "primary-button",

                        () => send("Checkout")
                    ),

                    button(

                        "Find more food",

                        "outline-button",

                        () => send("Suggest different food")
                    )
                );

                turn.content.append(actions);

                break;
            }


            case "preview":

            case "high_ack": {

                ui.chatApproval = result.action;

                const actions = createPanel();

                actions.append(

                    button(

                        result.action === "high_ack"

                            ? "Approve high total"

                            : "Confirm simulated order",

                        "primary-button",

                        () => send("yes")
                    ),

                    button(

                        "Not now",

                        "outline-button",

                        () => send("no")
                    )
                );

                turn.content.append(actions);

                break;
            }


            case "placed":

                if (result.order?.order_id) {

                    track(result.order.order_id);

                    toast(
                        "Simulated order placed successfully."
                    );
                }

                break;


            case "track":

                if (result.order?.order_id) {

                    track(result.order.order_id);
                }

                break;


            case "cancelled":

                if (result.order?.order_id) {

                    track(result.order.order_id);
                }

                break;
        }
    }


    // ==========================================
    // UPDATED CHAT FUNCTION
    // ==========================================

    send = async function (text) {

        text = String(text || "").trim();

        if (!text || !guard()) return;

        setView("genie");

        invalidateUI();

        disableOldOptions();

        setBusy(true);

        makeTurn(text, true);

        $("message").value = "";

        const turn = makeTurn(
            "Thinking…",
            false
        );

        const trace = makeTrace(turn);

        let reply = "";

        let last = null;

        try {

            await stream(

                "/api/chat",

                {

                    method: "POST",

                    body: JSON.stringify({
                        message: text
                    })
                },

                event => {

                    if (event.type === "tool_start") {

                        const line = node(
                            "div",
                            "trace-row"
                        );

                        line.append(

                            node("i"),

                            node(

                                "span",

                                "",

                                event.name + " · running"
                            )
                        );

                        trace.d.append(line);

                        trace.rows.push({

                            name: event.name,

                            line,

                            finished: false
                        });

                        trace.summary.textContent =

                            "MCP tools · " +

                            trace.completed + "/" +

                            trace.rows.length +

                            " complete";
                    }

                    if (event.type === "tool_end") {

                        const item = trace.rows.find(

                            x => x.name === event.name

                                && !x.finished
                        );

                        if (item) {

                            item.finished = true;

                            item.line.classList.add(

                                event.ok ? "done" : "bad"
                            );

                            item.line.lastChild.textContent =

                                (event.ok ? "✓ " : "✕ ") +

                                event.name +

                                " · " +

                                event.summary;

                            trace.completed++;

                            trace.summary.textContent =

                                "MCP tools · " +

                                trace.completed + "/" +

                                trace.rows.length +

                                " complete";
                        }
                    }

                    if (event.type === "delta") {

                        reply += event.text;

                        turn.message.textContent = reply;
                    }

                    if (event.type === "error") {

                        throw Error(event.message);
                    }

                    if (event.type === "done") {

                        last = event.result;

                        turn.message.textContent = last.reply;

                        trace.d.open = false;

                        trace.summary.textContent =

                            trace.rows.length +

                            " MCP tool calls · " +

                            last.latency_ms +

                            " ms";

                        renderAgentResult(
                            turn,
                            last
                        );
                    }

                    scrollChat();
                }
            );

            if (!last) {

                throw Error(
                    "Response stream ended before completion."
                );
            }

        } catch (error) {

            turn.message.textContent =

                "Unable to complete your request: " +

                error.message;

            toast(error.message, true);

            try {

                renderCart(
                    await api("/api/cart")
                );

            } catch {}

        } finally {

            setBusy(false);

            $("message").focus();

            scrollChat();
        }
    };


    // ==========================================
    // UPDATED CONVERSATION RESET
    // ==========================================

    const originalResetChat = resetChat;

    resetChat = async function () {

        if (!guard()) return;

        setDialog("resetDialog", false);

        setBusy(true);

        try {

            let completed = false;

            await stream(

                "/api/chat",

                {

                    method: "POST",

                    body: JSON.stringify({

                        message: "reset chat"
                    })
                },

                event => {

                    if (event.type === "error") {

                        throw Error(event.message);
                    }

                    if (event.type === "done") {

                        if (event.result.action === "reset") {

                            completed = true;

                            renderCart(
                                event.result.cart
                            );
                        }
                    }
                }
            );

            if (!completed) {

                throw Error(
                    "The conversation could not be reset."
                );
            }

            clearVisual();

            toast(
                "Conversation cleared. Cart preserved."
            );

        } catch (error) {

            toast(error.message, true);

        } finally {

            setBusy(false);
        }
    };

    $("resetConfirm").removeEventListener(
        "click",
        originalResetChat
    );

    $("resetConfirm").addEventListener(
        "click",
        resetChat
    );


    console.log(
        "Twiggy Genie V4 frontend loaded successfully."
    );

})();

/* TWIGGY BILLING UI V1 */

(function () {
    "use strict";

    const originalRenderCart = renderCart;
    const originalRenderPreview = renderPreview;
    const originalStream = stream;

    function hasBilling(cart) {
        return cart &&
            typeof cart.subtotal === "number" &&
            Number.isFinite(cart.subtotal);
    }

    function billingRow(label, value, discount = false) {
        const row = document.createElement("div");

        row.style.display = "flex";
        row.style.justifyContent = "space-between";
        row.style.alignItems = "center";
        row.style.fontSize = "13px";
        row.style.padding = "6px 0";
        row.style.gap = "10px";

        const name = document.createElement("span");
        name.textContent = label;

        const amount = document.createElement("strong");
        amount.textContent = discount && value > 0
            ? "−" + fmt(value)
            : fmt(value);

        if (discount && value > 0) {
            row.style.color = "#27843c";
        }

        row.append(name, amount);

        return row;
    }

    function notice(text, color, background) {
        const element = document.createElement("div");

        element.textContent = text;
        element.style.color = color;
        element.style.background = background;
        element.style.fontSize = "12px";
        element.style.padding = "10px";
        element.style.borderRadius = "8px";
        element.style.margin = "8px 0";

        return element;
    }

    function couponNames(cart) {
        if (!Array.isArray(cart.coupons)) {
            return "";
        }

        return cart.coupons
            .map(coupon => {
                if (typeof coupon === "string") return coupon;
                return coupon?.code || coupon?.coupon || "";
            })
            .filter(Boolean)
            .join(", ");
    }

    function createBill(cart, includeSubtotal = true) {
        const bill = document.createElement("div");

        const discount = Number(cart.discount || 0);
        const coupons = couponNames(cart);

        if (includeSubtotal) {
            bill.append(
                billingRow("Food subtotal", cart.subtotal)
            );
        }

        bill.append(
            billingRow("Delivery fee", cart.delivery_fee || 0),
            billingRow("Packaging fee", cart.packaging_fee || 0),
            billingRow(
                coupons ? "Discount (" + coupons + ")" : "Discount",
                discount,
                true
            )
        );

        if (discount > 0) {
            bill.append(
                notice(
                    "You saved " + fmt(discount) + " on this order!",
                    "#237A3B",
                    "#E8F3E8"
                )
            );
        }

        if (cart.minimum_order_met === false) {
            bill.append(
                notice(
                    "Restaurant minimum order not met. Add more items before checkout.",
                    "#9A3412",
                    "#FFF1E6"
                )
            );
        }

        return bill;
    }

    // Update live cart.

    renderCart = function (cart) {
        originalRenderCart(cart);

        if (!cart) return;

        document.getElementById("genieBillingDetails")?.remove();

        const subtotal = document.getElementById("subtotal");
        const total = document.getElementById("total");
        const sideBudget = document.getElementById("sideBudget");

        if (sideBudget && cart.budget != null) {
            sideBudget.textContent = fmt(cart.budget);
        }

        if (!hasBilling(cart)) return;

        if (subtotal) {
            subtotal.textContent = fmt(cart.subtotal);
        }

        if (total) {
            total.textContent = fmt(cart.total);
        }

        if (!cart.items?.length || !subtotal) return;

        const bill = createBill(cart, false);
        bill.id = "genieBillingDetails";

        subtotal.parentElement.insertAdjacentElement(
            "afterend",
            bill
        );

        if (cart.minimum_order_met === false) {
            const checkoutButton =
                document.getElementById("checkout");

            if (checkoutButton) {
                checkoutButton.disabled = true;
            }
        }
    };

    // Update checkout preview.

    renderPreview = function (preview) {
        originalRenderPreview(preview);

        const cart = preview.cart;

        if (!hasBilling(cart)) return;

        const root =
            document.getElementById("previewContent");

        const totalRow =
            root?.querySelector(".preview-total");

        if (!root || !totalRow) return;

        root.insertBefore(
            createBill(cart, true),
            totalRow
        );

        root.append(
            notice(
                "Simulated pricing and offers. No real payment will be collected.",
                "#666666",
                "#F4F4F4"
            )
        );
    };

    // Refresh cart from the backend after chat operations.

    stream = async function (path, options, onEvent) {
        let completed = false;

        const result = await originalStream(
            path,
            options,
            event => {
                onEvent(event);

                if (event.type === "done") {
                    completed = true;
                }
            }
        );

        if (path === "/api/chat" && completed) {
            try {
                renderCart(await api("/api/cart"));
            } catch (error) {
                console.warn(
                    "Unable to refresh billing:",
                    error
                );
            }
        }

        return result;
    };

    if (ui.cart) {
        renderCart(ui.cart);
    }

    console.log("Twiggy billing UI loaded successfully.");

})();
/* TWIGGY RAZORPAY TEST CHECKOUT */

(function () {

    "use strict";

    const previousStream = stream;
    const previousPreview = renderPreview;
    const previousApprove = approveOrder;

    const CALLBACK_KEY = "twiggy-test-payment-callback";

    let memoryCallback = null;
    let sdkPromise = null;


    // ==========================================
    // SAVE PENDING VERIFICATION
    // ==========================================

    function ownerId() {

        return ui.profile?.user_id || null;
    }


    function rememberCallback(body) {

        const saved = {
            owner: ownerId(),
            body
        };

        memoryCallback = saved;

        if (saved.owner) {

            try {

                sessionStorage.setItem(
                    CALLBACK_KEY,
                    JSON.stringify(saved)
                );

            } catch (_) {}
        }
    }


    function savedCallback() {

        let saved = memoryCallback;

        if (!saved) {

            try {

                saved = JSON.parse(
                    sessionStorage.getItem(
                        CALLBACK_KEY
                    ) || "null"
                );

            } catch (_) {}
        }

        return saved?.owner &&
            saved.owner === ownerId()
                ? saved.body
                : null;
    }


    function clearCallback() {

        memoryCallback = null;

        try {

            sessionStorage.removeItem(
                CALLBACK_KEY
            );

        } catch (_) {}
    }


    // ==========================================
    // LOAD OFFICIAL RAZORPAY CHECKOUT
    // ==========================================

    function loadRazorpay() {

        if (typeof window.Razorpay === "function") {

            return Promise.resolve();
        }

        if (sdkPromise) {
            return sdkPromise;
        }

        sdkPromise = new Promise((resolve, reject) => {

            const script =
                document.createElement("script");

            script.src =
                "https://checkout.razorpay.com/v1/checkout.js";

            script.async = true;

            script.onload = () => {

                if (typeof window.Razorpay === "function") {

                    resolve();

                } else {

                    reject(
                        new Error(
                            "Razorpay Checkout could not load."
                        )
                    );
                }
            };

            script.onerror = () => {

                script.remove();

                reject(
                    new Error(
                        "Unable to load Razorpay Checkout. Check your internet connection."
                    )
                );
            };

            document.head.append(script);

        }).catch(error => {

            sdkPromise = null;

            throw error;
        });

        return sdkPromise;
    }


    // ==========================================
    // VERIFY PAYMENT WITH BACKEND
    // ==========================================

    async function verifyPayment(body) {

        let result;

        for (let attempt = 0; attempt < 3; attempt++) {

            try {

                result = await api(
                    "/api/payments/verify",
                    {
                        method: "POST",
                        body: JSON.stringify(body)
                    }
                );

                break;

            } catch (error) {

                if (
                    attempt === 2 ||
                    !/capture is pending/i.test(error.message)
                ) {

                    throw error;
                }

                await new Promise(
                    resolve => setTimeout(
                        resolve,
                        1500
                    )
                );
            }
        }

        if (
            !result?.verified ||
            !result.order?.order_id ||
            result.order.payment_status !== "TEST_PAID"
        ) {

            throw new Error(
                "Server has not confirmed the test payment."
            );
        }

        clearCallback();

        invalidateUI();

        renderCart(result.cart);

        openCart(false);

        setView("genie");

        makeTurn(

            "Test payment verified. " +

            "Simulated food order placed successfully!\n" +

            "Order ID: " +
            result.order.order_id +

            "\nTotal: " +
            fmt(result.order.total),

            false
        );

        track(result.order.order_id);

        toast(
            "Test payment verified. Order placed."
        );

        scrollChat();
    }


    // ==========================================
    // OPEN RAZORPAY PAYMENT WINDOW
    // ==========================================

    async function openPayment(payment) {

        if (

            payment?.mode !== "test" ||

            payment?.status !== "ready" ||

            !String(payment.key_id || "").startsWith(
                "rzp_test_"
            ) ||

            !Number.isInteger(payment.amount) ||

            payment.amount <= 0 ||

            payment.currency !== "INR"

        ) {

            throw new Error(
                "Invalid or unavailable test payment."
            );
        }

        const saved = savedCallback();

        if (saved) {

            if (saved.attempt_id !== payment.attempt_id) {

                throw new Error(
                    "Another payment verification is pending."
                );
            }

            return verifyPayment(saved);
        }

        await loadRazorpay();

        setDialog("checkoutDialog", false);

        await new Promise((resolve, reject) => {

            let checking = false;

            let settled = false;


            function finish(error) {

                if (settled) return;

                settled = true;

                if (error) {

                    reject(error);

                } else {

                    resolve();
                }
            }


            const checkout = new window.Razorpay({

                key: payment.key_id,

                amount: payment.amount,

                currency: payment.currency,

                order_id: payment.razorpay_order_id,

                name: "Twiggy Genie",

                description:
                    "Test payment - simulated food order",

                theme: {
                    color: "#d9502e"
                },


                // Payment success callback.

                handler: async function (response) {

                    if (checking) return;

                    checking = true;

                    const body = {

                        attempt_id: payment.attempt_id,

                        razorpay_order_id:
                            response.razorpay_order_id,

                        razorpay_payment_id:
                            response.razorpay_payment_id,

                        razorpay_signature:
                            response.razorpay_signature
                    };

                    rememberCallback(body);

                    try {

                        await verifyPayment(body);

                        finish();

                    } catch (error) {

                        finish(error);
                    }
                },


                // Handle checkout closing.

                modal: {

                    ondismiss: function () {

                        if (!checking) {

                            toast(
                                "Test checkout closed. Your pending payment can be resumed."
                            );

                            finish();
                        }
                    }
                }
            });


            // Handle payment failure.

            checkout.on(

                "payment.failed",

                function () {

                    toast(
                        "Test payment failed. Retry in checkout or resume later.",
                        true
                    );
                }
            );


            try {

                checkout.open();

            } catch (error) {

                finish(error);
            }
        });
    }


    // ==========================================
    // PREVENT CONCURRENT PAYMENT OPERATIONS
    // ==========================================

    async function paymentTask(task) {

        if (!guard()) return;

        ui.mutation = true;

        $("approveOrder").disabled = true;

        renderCart(ui.cart);

        try {

            await task();

        } catch (error) {

            toast(

                savedCallback()

                    ? "Verification incomplete. Do not pay again. Resume verification. " +
                      error.message

                    : error.message,

                true
            );

        } finally {

            ui.mutation = false;

            $("approveOrder").disabled = false;

            renderCart(ui.cart);
        }
    }


    // ==========================================
    // RESUME EXISTING PAYMENT
    // ==========================================

    async function resumePayment(attemptId) {

        await paymentTask(async () => {

            const saved = savedCallback();

            if (saved) {

                if (
                    attemptId &&
                    saved.attempt_id !== attemptId
                ) {

                    throw new Error(
                        "Another payment verification is pending."
                    );
                }

                return verifyPayment(saved);
            }

            const result = await api(
                "/api/payments/pending"
            );

            if (
                !result.pending ||
                (
                    attemptId &&
                    result.pending.attempt_id !== attemptId
                )
            ) {

                throw new Error(
                    "No matching pending payment. Check your orders."
                );
            }

            await openPayment(result.pending);
        });
    }


    // ==========================================
    // UPDATE CHECKOUT BUTTON
    // ==========================================

    renderPreview = function (preview) {

        previousPreview(preview);

        if (!preview.requires_high_total_ack) {

            $("approveOrder").textContent =
                savedCallback()

                    ? "Verify pending test payment"

                    : "Proceed to test payment";

            api("/api/payments/options").then(options=>{
                if(ui.preview!==preview || !preview.confirmation_id) return;
                const root=$("previewContent");
                if(root.querySelector(".twiggy-demo-action")) return;
                const actions=node("div","twiggy-demo-action");
                if(options.mode==="razorpay_test") {
                    actions.append(button("Check Razorpay connection","outline-button full",async()=>{
                        try {
                            const status=await api("/api/payments/health");
                            toast(status.reason,!status.available);
                        } catch(error){toast(error.message,true);}
                    }));
                }
                if(options.demo_available&&!savedCallback()){
                    actions.append(node("p","muted","Competition demo option — no payment collected."));
                    actions.append(button("Place simulated order (no payment)","outline-button full",()=>paymentTask(async()=>{
                        if(ui.preview!==preview) throw Error("Review your order again.");
                        if(!window.confirm("Place this competition demo order without any payment?")) return;
                        const order=await api("/api/payments/demo",{
                            method:"POST",body:JSON.stringify({confirmation_id:preview.confirmation_id,confirmed:true})
                        });
                        if(order.payment_status!=="NOT_COLLECTED") throw Error("Demo status was not confirmed.");
                        setDialog("checkoutDialog",false);
                        invalidateUI();
                        renderCart(await api("/api/cart"));
                        openCart(false);
                        track(order.order_id);
                        setView("orders");
                        toast("Demo order placed. No payment collected.");
                    })));
                }
                root.append(actions);
            }).catch(()=>{});
        }
    };


    // ==========================================
    // MANUAL CART CHECKOUT
    // ==========================================

    approveOrder = async function () {

        if (!guard() || !ui.preview) return;

        if (ui.preview.requires_high_total_ack) {

            return previousApprove();
        }

        const confirmationId =
            ui.preview.confirmation_id;

        await paymentTask(async () => {

            const saved = savedCallback();

            if (saved) {

                return verifyPayment(saved);
            }

            const payment = await api(

                "/api/payments/start",

                {

                    method: "POST",

                    body: JSON.stringify({

                        confirmation_id: confirmationId
                    })
                }
            );

            await openPayment(payment);
        });
    };


    // Replace the previous checkout event handler.

    $("approveOrder").removeEventListener(
        "click",
        previousApprove
    );

    $("approveOrder").addEventListener(
        "click",
        approveOrder
    );


    // ==========================================
    // CHATBOT PAYMENT BUTTON
    // ==========================================

    stream = async function (
        path,
        options,
        onEvent
    ) {

        return previousStream(

            path,

            options,

            event => {

                onEvent(event);

                if (
                    path !== "/api/chat" ||
                    event.type !== "done"
                ) {

                    return;
                }

                const result = event.result;

                const turns = $("messages").querySelectorAll(
                    ".assistant-turn .message-content"
                );

                const content = turns[
                    turns.length - 1
                ];

                if (!content) return;


                // Update the chat confirmation button.

                if (result.action === "preview") {

                    const confirm = content.querySelector(
                        ".turn-actions .primary-button"
                    );

                    if (confirm) {

                        confirm.textContent =
                            "Proceed to test payment";
                    }
                }


                // Display Razorpay payment action.

                if (

                    [
                        "payment_required",
                        "payment_pending"
                    ].includes(result.action)

                    && result.payment?.status === "ready"

                ) {

                    const actions = node(
                        "div",
                        "turn-actions"
                    );

                    const label = savedCallback()

                        ? "Verify pending test payment"

                        : result.action === "payment_pending"

                            ? "Resume test payment"

                            : "Pay in Test Mode - " +
                              fmt(result.payment.amount / 100);

                    actions.append(

                        button(

                            label,

                            "primary-button",

                            () => resumePayment(
                                result.payment.attempt_id
                            )
                        )
                    );

                    content.append(actions);
                }


                // Remove the outdated billing message.

                for (
                    const el of content.querySelectorAll(
                        "p,small,div"
                    )
                ) {

                    if (

                        !el.children.length &&

                        el.textContent.trim() ===
                        "Estimated fees and discounts are not yet connected to checkout billing."

                    ) {

                        el.textContent =
                            "Eligible fees and discounts are included in checkout billing.";
                    }
                }

                scrollChat();
            }
        );
    };


    console.log(
        "Twiggy Razorpay Test Checkout loaded."
    );

})();