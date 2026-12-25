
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
