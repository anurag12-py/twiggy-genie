/* TWIGGY GENIE - GROUP ORDER INTERFACE V2 */

(function () {
    "use strict";

    const composer = document.getElementById("chatForm");

    if (!composer || document.getElementById("genieGroupButton")) {
        return;
    }

    // ==========================================
    // GROUP ORDER DESIGN
    // ==========================================

    const style = document.createElement("style");

    style.textContent = `
        #genieGroupDialog {
            width: min(740px, 94vw);
            max-height: 88vh;
            overflow: auto;
            border: 1px solid #e1e5da;
            border-radius: 20px;
            padding: 22px;
            color: #233a2c;
            background: #fff;
        }

        #genieGroupDialog::backdrop {
            background: #15271fc0;
        }

        #genieGroupDialog h2,
        #genieGroupDialog h3 {
            margin: 0 0 10px;
        }

        #genieGroupDialog .group-head,
        #genieGroupDialog .group-row {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
        }

        #genieGroupDialog .group-row {
            padding: 10px 0;
            border-bottom: 1px solid #ecece5;
        }

        #genieGroupDialog .group-card {
            border: 1px solid #e0e4da;
            border-radius: 12px;
            padding: 13px;
            margin: 12px 0;
        }

        #genieGroupDialog .group-form {
            display: grid;
            gap: 10px;
        }

        #genieGroupDialog input:not([type=checkbox]),
        #genieGroupDialog select {
            width: 100%;
            padding: 11px;
            border: 1px solid #dce0d5;
            border-radius: 9px;
            font: inherit;
            background: white;
            color: #24352a;
            box-sizing: border-box;
        }

        #genieGroupDialog .group-checks {
            display: grid;
            grid-template-columns: repeat(2, minmax(0,1fr));
            gap: 8px;
        }

        #genieGroupDialog .group-checks label {
            display: flex;
            align-items: center;
            gap: 6px;
        }

        #genieGroupDialog .group-controls {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
        }

        #genieGroupDialog .group-small {
            font-size: 12px;
            color: #68766b;
            line-height: 1.5;
        }

        #genieGroupDialog .group-menu {
            max-height: 300px;
            overflow: auto;
        }

        #genieGroupDialog .group-status {
            min-height: 18px;
            font-size: 12px;
            margin: 6px 0;
        }

        #genieGroupDialog .group-bill-row { display:flex; justify-content:space-between; gap:12px; padding:5px 0; }
        #genieGroupDialog .group-budget-progress { height:8px; background:#e5eae2; border-radius:10px; overflow:hidden; }
        #genieGroupDialog .group-budget-progress > div { height:100%; background:#58915b; }
        #genieGroupDialog .group-danger { color:#a43229; border-color:#e9c8c0; }
        #genieGroupDialog .group-form label, #genieGroupDialog .group-card > label { display:grid; gap:5px; margin:5px 0; }
        #genieGroupDialog .group-checks label { display:flex; }
        #genieGroupDialog .group-card .group-controls { margin:8px 0; }
        #genieGroupDialog .group-status { overflow-wrap:anywhere; }
        #genieGroupDialog button:disabled {
            opacity: .45;
            cursor: not-allowed;
        }

        #genieGroupButton {
            font-size: 13px;
            padding: 11px 16px;
            color: #274c37;
        }

        @media(max-width:600px) {
            #genieGroupDialog {
                padding: 14px;
            }

            #genieGroupDialog .group-row {
                align-items: flex-start;
            }
        }
    `;

    document.head.append(style);

    // ==========================================
    // UI HELPERS
    // ==========================================

    function el(tag, cls, text) {

        const n = document.createElement(tag);

        if (cls) n.className = cls;

        if (text !== undefined) n.textContent = text;

        return n;
    }

    function button(text, handler, primary = false) {

        const b = el(
            "button",
            primary ? "primary-button" : "outline-button",
            text
        );

        b.type = "button";
        b.addEventListener("click", handler);

        return b;
    }

    function money(value) {

        return "₹" + Number(value || 0).toLocaleString("en-IN");
    }

    const dialog = el("dialog");

    dialog.id = "genieGroupDialog";

    const header = el("div", "group-head");

    header.append(
        el("h2", "", "Group ordering"),
        button("Close", () => dialog.close())
    );

    const status = el("div", "group-status");

    status.setAttribute("role", "status");

    const body = el("div");

    dialog.append(header, status, body);

    document.body.append(dialog);

    let activeRoom = null;
    let busy = false;
    let lastRender = "";
    let generation = 0;
    let poll = null;

    function showStatus(message, error = false) {

        status.textContent = message;

        status.style.color = error
            ? "#a43229"
            : "#55765a";
    }

    function stopPolling() {

        if (poll) clearInterval(poll);

        poll = null;
    }

    function beginView() {

        generation++;

        stopPolling();

        activeRoom = null;
        lastRender = "";

        body.replaceChildren();

        showStatus("");

        return generation;
    }

    function req(path, method = "GET", data) {

        return api(path, {
            method,
            ...(data === undefined
                ? {}
                : {body: JSON.stringify(data)})
        });
    }

    function roomPath(id, suffix = "") {

        return "/api/groups/" +
            encodeURIComponent(id) +
            suffix;
    }

    function readInvite(value) {

        const input = String(value || "").trim();

        let code = input;

        try {
            const parsed = new URL(input);

            code = parsed.searchParams.get("group") || "";

        } catch (_) {}

        return /^[A-Za-z0-9_-]{24,80}$/.test(code)
            ? code
            : "";
    }

    function field(label, control) {

        const container = el("label");

        container.append(
            el("span", "", label),
            control
        );

        return container;
    }

    // ==========================================
    // ALLERGY AND PARTICIPANT FORM
    // ==========================================

    function makePersonForm() {

        const root = el("div", "group-form");

        const name = el("input");

        name.type = "text";
        name.placeholder = "Your name";
        name.maxLength = 40;

        const checks = el("div", "group-checks");

        const choices = [
            ["peanut", "Peanuts"],
            ["dairy", "Dairy"],
            ["gluten", "Gluten"],
            ["egg", "Eggs"],
            ["tree_nut", "Tree nuts"],
            ["soy", "Soy"],
            ["shellfish", "Shellfish"]
        ];

        const inputs = [];

        for (const [value, label] of choices) {

            const c = el("input");

            c.type = "checkbox";
            c.value = value;

            const l = el("label");

            l.append(
                c,
                document.createTextNode(label)
            );

            checks.append(l);
            inputs.push(c);
        }

        const other = el("input");

        other.placeholder =
            "Other known allergy (if any)";

        const confirm = el("input");

        confirm.type = "checkbox";

        const confirmation = el("label");

        confirmation.append(
            confirm,
            document.createTextNode(
                " I confirm the listed known allergies, or none if unchecked."
            )
        );

        root.append(
            field("Display name", name),
            el("strong", "", "Select your known allergies"),
            checks,
            other,
            confirmation,
            el(
                "p",
                "group-small",
                "Existing restrictions remain active. Actual ingredients and cross-contact cannot be verified by this demo catalogue."
            )
        );

        return {

            root,

            value() {

                if (!name.value.trim()) {
                    throw Error("Enter your name.");
                }

                if (other.value.trim()) {
                    throw Error(
                        "The catalogue cannot verify other allergens; do not rely on this group menu for that restriction."
                    );
                }

                if (!confirm.checked) {
                    throw Error(
                        "Please confirm your allergies first."
                    );
                }

                return {
                    name: name.value.trim(),

                    allergens: inputs
                        .filter(x => x.checked)
                        .map(x => x.value),

                    allergy_confirmed: true
                };
            }
        };
    }

    async function action(fn) {

        if (busy) return;

        busy = true;

        try {

            showStatus("");

            await fn();

        } catch (err) {

            showStatus(
                err.message || "Group request failed.",
                true
            );

        } finally {

            busy = false;
        }
    }

    // ==========================================
    // CREATE AND JOIN GROUP DASHBOARD
    // ==========================================

    function budgetValue(input) {
        const n = Number(input.value);
        if (!input.value.trim() || !Number.isInteger(n) || n < 1 || n > 100000) {
            throw Error("Enter a whole-rupee group budget between ₹1 and ₹100,000.");
        }
        return n;
    }

    function budgetInput(value = "") {
        const input = el("input");
        input.type = "number"; input.min = "1"; input.max = "100000"; input.step = "1";
        input.placeholder = "e.g. 1000";
        if (value !== null) input.value = value;
        return input;
    }

    function destructive(label, fn) {
        const b = button(label, fn);
        b.classList.add("group-danger");
        return b;
    }

    async function removeGroup(group, leave = false) {
        const completed = ["paid", "simulated"].includes(
            group.status
        );

        const message = leave
            ? "Leave this group and remove your selected items?"
            : completed
                ? "Remove this completed group for everyone? Your order and payment history will be preserved."
                : "Delete this group for everyone? Members will lose access and invitation links will stop working.";

        if (!window.confirm(message)) return;
        await req(roomPath(group.group_id, leave ? "/leave" : ""), leave ? "POST" : "DELETE");
        await dashboard();
        showStatus(leave ? "You left the group." : "Group deleted.");
    }

    async function dashboard(invite = "") {
        const view = beginView();
        body.append(el("p","group-small","Create a shared cart with your own budget, or join a friend's invitation. The host pays the final test bill."));
        const create = el("div","group-card");
        create.append(el("h3","","Create group"));
        const budget = budgetInput();
        const host = makePersonForm();
        const restaurants = el("select");
        const placeholder = el("option","","Find matching restaurants first");
        placeholder.value = ""; restaurants.append(placeholder);
        let preferenceVersion = 0;
        const reset = () => {
            preferenceVersion++;
            restaurants.replaceChildren(placeholder);
            restaurants.disabled = true;
        };
        restaurants.disabled = true;
        host.root.addEventListener("input",reset);
        budget.addEventListener("input",reset);
        create.append(
            field("Total group budget (₹, including fees)",budget),
            host.root,
            button("Find matching restaurants", () => action(async () => {
                const data = {...host.value(),budget:budgetValue(budget)};
                const version = preferenceVersion;
                restaurants.replaceChildren(placeholder);
                restaurants.disabled = true;
                const result = await req("/api/group-restaurants","POST",data);
                if (version!==preferenceVersion || generation!==view || !dialog.open) return;
                for (const x of result.restaurants || []) {
                    const o = el("option","",x.name+" · "+x.eligible_count+" matching · from "+money(x.starting_price));
                    o.value=x.id; restaurants.append(o);
                }
                restaurants.disabled = !result.restaurants?.length;
                showStatus(result.restaurants?.length
                    ? result.restaurants.length+" matching restaurants found. Active exclusions: "+
                        (result.active_allergens?.join(", ")||"none listed")+"."
                    : "No matching restaurants under this budget and your confirmed restrictions. Active exclusions: "+
                        (result.active_allergens?.join(", ")||"none listed")+".",
                    !result.restaurants?.length);
            }),true),
            field("Restaurant",restaurants),
            button("Create group", () => action(async () => {
                if (!restaurants.value) throw Error("Find and select a matching restaurant.");
                const result = await req("/api/groups","POST",{
                    restaurant_id:restaurants.value,...host.value(),budget:budgetValue(budget)
                });
                await openRoom(result.group_id);
            }),true)
        );
        const join = el("div","group-card");
        join.append(el("h3","","Join group"));
        const inviteInput = el("input");
        inviteInput.placeholder="Paste invitation or group code"; inviteInput.value=invite;
        const guest = makePersonForm();
        join.append(field("Invitation",inviteInput),guest.root,
            button("Join group", () => action(async () => {
                const id = readInvite(inviteInput.value);
                if (!id) throw Error("Enter a valid group invitation.");
                const result=await req(roomPath(id,"/join"),"POST",guest.value());
                await openRoom(result.group_id);
            }),true)
        );
        const myGroups = el("div","group-card");
        myGroups.append(el("h3","","My groups"));
        body.append(myGroups,...(invite?[join,create]:[create,join]));
        try {
            const result=await req("/api/groups");
            if (generation!==view || !dialog.open) return;
            for (const x of result.groups || []) {
                const row=el("div","group-row"), detail=el("div"), controls=el("div","group-controls");
                detail.append(el("strong","",x.restaurant_name),
                    el("div","group-small",x.status.replaceAll("_"," ")+" · "+x.members.length+" members"),
                    el("div","group-small",x.budget==null?"Budget not set":money(x.bill.total)+" / "+money(x.budget)));
                controls.append(button("Open",()=>action(()=>openRoom(x.group_id))));
                if (x.can_delete === true && x.is_host) {
                    controls.append(destructive("Delete",()=>action(()=>removeGroup(x))));
                } else if (!x.payment_status && !x.is_host && x.status!=="locked") {
                    controls.append(destructive("Leave",()=>action(()=>removeGroup(x,true))));
                }
                row.append(detail,controls); myGroups.append(row);
            }
            if (!result.groups?.length) myGroups.append(el("p","group-small","No groups yet."));
        } catch (error) {
            if (generation===view) showStatus(error.message,true);
        }
    }

    function billLine(label, value, strong=false) {
        const row=el("div","group-bill-row");
        row.append(el(strong?"strong":"span","",label),el(strong?"strong":"span","",value));
        return row;
    }
    function billContent(parent,bill) {
        parent.append(billLine("Food subtotal",money(bill.subtotal)),
                      billLine("Delivery fee",money(bill.delivery_fee)),
                      billLine("Packaging fee",money(bill.packaging_fee)),
                      billLine("Discount"+(bill.coupons?.length?" ("+bill.coupons.join(", ")+")":""),bill.discount?"−"+money(bill.discount):money(0)),
                      billLine("Total",money(bill.total),true));
        if (!bill.minimum_order_met) {
            const shortfall=(bill.restaurant_bills||[]).reduce((n,x)=>n+(x.minimum_order_shortfall||0),0);
            parent.append(el("p","group-small","Add "+money(shortfall)+" in food subtotal to meet the restaurant minimum."));
        }
    }

    async function refreshAfter(fn) {
        await fn(); lastRender=""; await refreshRoom();
    }

    function renderRoom(group,menu) {
        const fp=JSON.stringify([group,menu]);
        if (fp===lastRender) return;
        lastRender=fp;
        const menuScroll=body.querySelector(".group-menu")?.scrollTop||0;
        body.replaceChildren();
        const gid=group.group_id, open=group.status==="open", unpaid=!group.payment_status;
        const info=el("div","group-card"), controls=el("div","group-controls");
        info.append(el("h3","",group.restaurant_name),
                    el("p","group-small",group.city+" · "+group.status.replaceAll("_"," ")+" · "+group.members.length+" members"),
                    el("p","",group.members.map(m=>m.name+(m.is_host?" (Host)":"")+(m.is_me?" (You)":"")).join(", ")));
        if (group.my_restrictions) {
            const r=group.my_restrictions;
            info.append(el("p","group-small",r.reason||
                ("Your diet: "+r.diet+" · Active exclusions: "+(r.allergens.join(", ")||"none listed")+
                ". Host restrictions also apply.")));
        }
        controls.append(button("My groups",()=>action(()=>dashboard())));
        if (open) {
            const link=el("input"); link.readOnly=true; link.value=location.origin+group.join_path;
            info.append(link);
            controls.append(button("Copy invitation",async()=>{
                try { await navigator.clipboard.writeText(link.value); showStatus("Invitation copied."); }
                catch (_) { link.focus(); link.select(); showStatus("Select and copy the invitation."); }
            }));
            if (["localhost","127.0.0.1"].includes(location.hostname)) {
                info.append(el("p","group-small","Localhost links work only on this device. Use a reachable address for other devices."));
            }
        }
        if (unpaid && group.is_host && group.status!=="expired") {
            controls.append(button(open?"Lock group":"Unlock group",()=>action(()=>refreshAfter(
                ()=>req(roomPath(gid,"/lock"),"POST",{locked:open})
            ))));
        }
        if (group.can_delete === true && group.is_host) controls.append(destructive("Delete group",()=>action(()=>removeGroup(group))));
        if (unpaid && !group.is_host && group.status!=="locked") controls.append(destructive("Leave group",()=>action(()=>removeGroup(group,true))));
        info.append(controls); body.append(info);

        const cart=el("div","group-card");
        cart.append(el("h3","","Shared group cart"));
        if (group.budget==null) cart.append(el("p","group-small","The host must set the group's own budget before adding dishes."));
        else {
            cart.append(billLine("Group budget",money(group.budget),true));
            const progress=el("div","group-budget-progress"), fill=el("div");
            fill.style.width=Math.max(0,Math.min(100,group.bill.total/group.budget*100))+"%";
            progress.append(fill);
            cart.append(progress,el("p","group-small",money(group.bill.total)+" used · "+money(Math.abs(group.remaining_budget))+
                (group.remaining_budget<0?" over budget":" remaining")));
        }
        if (group.is_host && open && unpaid) {
            const input=budgetInput(group.budget??"");
            const edit=el("div","group-controls");
            edit.append(field("Set total group budget (₹)",input),button("Save budget",()=>action(async()=>{
                const value=budgetValue(input);
                await refreshAfter(()=>req(roomPath(gid,"/budget"),"PUT",{budget:value}));
                showStatus("Group budget saved.");
            })));
            cart.append(edit);
        }
        for (const item of group.items||[]) {
            const row=el("div","group-row"), detail=el("div");
            detail.append(el("strong","",item.name+" × "+item.quantity),el("div","group-small",item.member+(item.is_mine?" (You)":"")));
            row.append(detail,el("strong","",money(item.line_total)));
            if (item.is_mine && open) row.append(button("Remove",()=>updateDish(item.dish_id,0)));
            cart.append(row);
        }
        if (!group.items.length) cart.append(el("p","group-small","Your shared cart is empty. Add a dish from the menu."));
        cart.append(el("h3","","Member food subtotals"));
        for (const m of group.members) cart.append(billLine(m.name+(m.is_me?" (You)":""),money(m.food_subtotal)));
        cart.append(el("p","group-small","Member amounts are food subtotals, not separate payments. The host pays the complete test bill."));
        billContent(cart,group.bill);
        if (group.status==="paid" || group.status==="simulated") {
            cart.append(el("h3","",group.status==="simulated"?"Demo order placed — no payment collected":"Test payment verified"),
                        el("p","","Order "+group.order_id),
                        el("strong","",group.order_status||"PLACED"));
            if (group.is_host) cart.append(button("View order history",()=>{
                dialog.close(); setView("orders");
            },true));
        } else if (group.status==="payment_pending") {
            cart.append(el("p","group-small","Shared cart is frozen while the test payment is pending."));
            if (group.is_host && ["ready","creating","creation_unknown"].includes(group.payment_status)) {
                cart.append(button("Check / resume test payment",()=>action(()=>resumePayment(gid)),true));
                if(group.payment_status!=="ready") cart.append(el("p","group-small",
                    "The existing receipt will be searched after Razorpay access is restored. No new payment is created."));
            } else if (group.is_host) {
                cart.append(el("p","group-small","Payment status: "+group.payment_status+". Reconcile this attempt before proceeding. Do not pay again."));
            }
        } else if (group.is_host && (open || group.status==="locked")) {
            const review=button("Review group order & lock",()=>action(()=>reviewGroup(gid)),true);
            review.disabled=!group.items.length||group.budget==null||group.remaining_budget<0||!group.bill.minimum_order_met;
            cart.append(review);
        } else if (!group.is_host && group.status!=="expired") {
            cart.append(el("p","group-small","Only the host can review and pay for this group order."));
        }
        body.append(cart);

        if (!unpaid) return;
        const menuCard=el("div","group-card"); menuCard.append(el("h3","","Choose your food"));
        const menuList=el("div","group-menu");
        const quantities=new Map(group.items.filter(i=>i.is_mine).map(i=>[i.dish_id,i.quantity]));
        let count=0;
        for (const dish of menu.dishes||[]) {
            if (dish.eligible) count++;
            const row=el("div","group-row"), detail=el("div"), actions=el("div","group-controls");
            detail.append(el("strong","",dish.name),el("div","group-small",money(dish.price)+" · "+dish.veg_type),
                          el("div","group-small","Listed allergens: "+(dish.allergens.join(", ")||"None listed")));
            if (!dish.eligible && dish.reason) {
                const reason=el("div","group-small",dish.reason); reason.style.color="#a43229"; detail.append(reason);
            }
            const qty=quantities.get(dish.id)||0;
            const add=button(qty?"Add another":"Add to group cart",()=>updateDish(dish.id,qty+1),true);
            add.disabled=!open||!dish.eligible||qty>=100;
            if (qty) {
                const less=button("−",()=>updateDish(dish.id,qty-1)); less.disabled=!open;
                actions.append(less,el("strong","",String(qty)+" in cart"));
            }
            actions.append(add); row.append(detail,actions); menuList.append(row);
        }
        menuCard.append(el("p","group-small",count+" dishes available to add for your current restrictions and remaining budget."),menuList);
        body.append(menuCard); menuList.scrollTop=menuScroll;
    }

    function updateDish(dishId,quantity) {
        return action(async()=>{
            if (!activeRoom) return;
            await refreshAfter(()=>req(roomPath(activeRoom,"/items"),"PUT",{dish_id:dishId,quantity}));
            showStatus(quantity?"Shared cart updated.":"Dish removed.");
        });
    }

    async function reviewGroup(gid) {
        const view=generation;
        const preview=await req(roomPath(gid,"/checkout/preview"),"POST");
        if (!dialog.open||view!==generation) return;
        stopPolling();
        lastRender="";
        body.replaceChildren();
        const card=el("div","group-card");
        card.append(el("h3","","Review group order"),el("p","group-small","The shared cart is locked while you review."),
                    el("p","","Delivery: "+preview.address));
        for (const item of preview.group.items) card.append(billLine(item.member+": "+item.name+" × "+item.quantity,money(item.line_total)));
        billContent(card,preview.cart);
        card.append(el("p","group-small","Quote valid for 5 minutes. Test Mode charges no real money."));
        if (preview.demo_enabled) card.append(el("p","group-small",
            "Competition demo fallback is enabled. A simulated order is not a paid Razorpay order."));
        const ack=el("input"); ack.type="checkbox";
        if (preview.requires_high_total_ack) {
            const label=el("label"); label.append(ack,document.createTextNode(" I explicitly approve this total above ₹2,000.")); card.append(label);
        }
        if (preview.test_enabled) card.append(
            button("Confirm & pay "+money(preview.cart.total)+" (test)",()=>action(async()=>{
                if (preview.requires_high_total_ack&&!ack.checked) throw Error("Confirm the high-value total first.");
                try {
                    const payment=await req(roomPath(gid,"/checkout/start"),"POST",{
                        quote_id:preview.quote_id,acknowledge_high_total:ack.checked
                    });
                    if (!dialog.open) return;
                    await launchPayment(gid,payment);
                } catch (err) {
                    // Keep the review and fallback action visible after preflight rejection.
                    if (dialog.open) {
                        try {
                            const latest=await req(roomPath(gid));
                            if(latest.payment_status) await openRoom(gid);
                        } catch (_) {}
                    }
                    throw err;
                }
            }),true),
            button("Check Razorpay connection",()=>action(async()=>{
                const result=await req("/api/payments/health");
                showStatus(result.reason,!result.available);
            }))
        );
        if (preview.demo_enabled) card.append(button("Place simulated group order (no payment)",()=>action(async()=>{
            if (preview.requires_high_total_ack&&!ack.checked) throw Error("Confirm the high-value total first.");
            if(!window.confirm("Place a competition demo order? No Razorpay payment will be created or collected.")) return;
            const result=await req(roomPath(gid,"/checkout/demo"),"POST",{
                quote_id:preview.quote_id,acknowledge_high_total:ack.checked,confirmed:true
            });
            if(result.payment_status!=="NOT_COLLECTED") throw Error("Demo status was not confirmed.");
            await openRoom(gid);
            showStatus("Demo order "+result.order_id+" placed. No payment collected.");
        })));
        card.append(button("Back to group",()=>action(()=>openRoom(gid))));
        body.append(card);
    }

    const GROUP_CALLBACK_KEY="twiggy-group-test-payment-callback-v2";
    let callbackMemory=null;
    let sdkPromise=null;
    const owner=()=>ui.profile?.user_id||null;
    function remember(gid,body) {
        callbackMemory={owner:owner(),gid,body};
        try { sessionStorage.setItem(GROUP_CALLBACK_KEY+"-"+gid,JSON.stringify(callbackMemory)); } catch(_){}
    }
    function saved(gid) {
        let val=callbackMemory?.gid===gid?callbackMemory:null;
        if (!val) {
            try { val=JSON.parse(sessionStorage.getItem(GROUP_CALLBACK_KEY+"-"+gid)||"null"); } catch(_){}
        }
        return val?.owner&&val.owner===owner()&&val.gid===gid?val.body:null;
    }
    function clearSaved(gid) {
        if (callbackMemory?.gid===gid) callbackMemory=null;
        try { sessionStorage.removeItem(GROUP_CALLBACK_KEY+"-"+gid); } catch(_){}
    }
    async function verifyCallback(gid,data) {
        let result;
        for (let attempt=0;attempt<3;attempt++) {
            try { result=await req(roomPath(gid,"/checkout/verify"),"POST",data); break; }
            catch (err) {
                if (attempt===2||!/capture is pending/i.test(err.message)) throw err;
                await new Promise(resolve=>setTimeout(resolve,1500));
            }
        }
        if (!result?.verified||result.order?.payment_status!=="TEST_PAID") throw Error("Server has not confirmed the group test payment.");
        clearSaved(gid);
        return result;
    }
    function loadSDK() {
        if (typeof window.Razorpay==="function") return Promise.resolve();
        if (!sdkPromise) sdkPromise=new Promise((resolve,reject)=>{
            const script=el("script"); script.async=true; script.src="https://checkout.razorpay.com/v1/checkout.js";
            script.onload=()=>typeof window.Razorpay==="function"?resolve():reject(Error("Razorpay Checkout could not load."));
            script.onerror=()=>{script.remove();reject(Error("Unable to load Razorpay Checkout."));};
            document.head.append(script);
        }).catch(err=>{sdkPromise=null;throw err;});
        return sdkPromise;
    }
    async function resumePayment(gid) {
        const callback=saved(gid);
        if (callback) {
            const result=await verifyCallback(gid,callback);
            await openRoom(gid); showStatus("Test payment verified: "+result.order.order_id); return;
        }
        const recovered=await req(roomPath(gid,"/checkout/recover"),"POST");
        if (recovered.verified) {
            clearSaved(gid);
            await openRoom(gid); showStatus("Test payment verified: "+recovered.order.order_id); return;
        }
        if (dialog.open) await launchPayment(gid,recovered.pending);
    }
    async function launchPayment(gid,payment) {
        if (payment?.mode!=="test"||payment.status!=="ready"||
            !String(payment.key_id||"").startsWith("rzp_test_")||!Number.isInteger(payment.amount)||payment.amount<=0||
            payment.currency!=="INR"||!String(payment.razorpay_order_id||"").startsWith("order_")) {
            throw Error("Invalid or unavailable test checkout.");
        }
        const who=owner();
        await loadSDK();
        if (!dialog.open||owner()!==who) return;
        // Razorpay's overlay must not sit behind a native modal dialog.
        await new Promise(resolve=>{
            dialog.addEventListener("close",resolve,{once:true}); dialog.close();
        });
        let message="Checkout closed. Check or resume the same group test payment.";
        let error=null;
        try {
            const result=await new Promise((resolve,reject)=>{
                let verifying=false,done=false;
                const finish=(err,value)=>{
                    if (done) return; done=true; err?reject(err):resolve(value);
                };
                const checkout=new window.Razorpay({
                    key:payment.key_id,amount:payment.amount,currency:"INR",order_id:payment.razorpay_order_id,
                    name:"Twiggy Genie",description:"Group food order · Test Mode",theme:{color:"#d9502e"},
                    handler:async response=>{
                        if (verifying||done) return; verifying=true;
                        try {
                            if (owner()!==who) throw Error("Return to the host account to recover this payment.");
                            const data={attempt_id:payment.attempt_id,razorpay_order_id:response.razorpay_order_id,
                                razorpay_payment_id:response.razorpay_payment_id,razorpay_signature:response.razorpay_signature};
                            remember(gid,data);
                            finish(null,await verifyCallback(gid,data));
                        } catch(err) { finish(err); }
                    },
                    modal:{ondismiss:()=>{if (!verifying) finish(null,null);}}
                });
                checkout.on("payment.failed",()=>toast("Test payment failed. Retry the same checkout or close it.",true));
                try { checkout.open(); } catch(err) { finish(err); }
            });
            if (result?.verified) message="Test payment verified: "+result.order.order_id;
        } catch(err) { error=err; }
        if (owner()===who) {
            if (!dialog.open) dialog.showModal();
            await openRoom(gid);
            if (error) throw error;
            showStatus(message);
        }
    }

    // ==========================================
    // LIVE GROUP CART REFRESH
    // ==========================================

    async function refreshRoom() {

        if (!activeRoom || !dialog.open) return;

        const view = generation;
        const id = activeRoom;

        const [group, menu] = await Promise.all([
            req(roomPath(id)),
            req(roomPath(id, "/menu"))
        ]);

        if (
            generation === view &&
            dialog.open &&
            activeRoom === id
        ) {

            renderRoom(group, menu);
        }
    }

    async function openRoom(id) {

        beginView();

        activeRoom = id;

        try {

            await refreshRoom();

        } catch (err) {

            activeRoom = null;

            body.append(
                button(
                    "Back to groups",
                    () => action(() => dashboard())
                )
            );

            throw err;
        }

        if (!dialog.open || activeRoom !== id) return;

        poll = setInterval(() => {

            if (!dialog.open || !activeRoom || busy) return;

            action(async () => {
                try {
                    await refreshRoom();
                } catch (err) {
                    if (/group not found or deleted/i.test(err.message)) {
                        await dashboard();
                        showStatus(
                            "This group was deleted by its host."
                        );
                    } else {
                        throw err;
                    }
                }
            });

        }, 4000);
    }

    dialog.addEventListener("close", () => {

        generation++;

        stopPolling();

        activeRoom = null;
    });

    // ==========================================
    // OPEN GROUP ORDER INTERFACE
    // ==========================================

    function openGroups(invite = "") {

        if (!guard()) return;

        setView("genie");

        if (!dialog.open) dialog.showModal();

        if (busy) return;

        action(() => dashboard(invite));
    }

    const groupButton = button("👥 Group order", () => {

        const invite = readInvite(
            new URLSearchParams(location.search).get("group")
        );

        openGroups(invite);
    });

    groupButton.id = "genieGroupButton";

    const toolbar =
        document.getElementById("genieVoiceToolbar");

    if (toolbar) {

        toolbar.insertBefore(
            groupButton,
            toolbar.querySelector(".voice-status")
        );

    } else {

        composer.insertAdjacentElement(
            "beforebegin",
            groupButton
        );
    }

    // ==========================================
    // CHATBOT GROUP ORDER COMMANDS
    // ==========================================

    const originalSend = send;

    send = async function(text) {

        const value = String(text || "").trim();

        const command = value
            .toLowerCase()
            .replace(/[.!?]+$/, "");

        if (
            /^(?:group order|create group order|start group order|join group|my groups)$/
                .test(command)
        ) {

            if (guard()) {

                document.getElementById("message").value = "";

                openGroups();
            }

            return;
        }

        return originalSend(text);
    };

    // ==========================================
    // INVITATION LINK HANDLING
    // ==========================================

    const invitation = readInvite(
        new URLSearchParams(location.search).get("group")
    );

    if (invitation) {

        let attempts = 0;

        const waiting = setInterval(() => {

            attempts++;

            if (
                ui.token &&
                ui.profile &&
                !ui.busy &&
                !ui.mutation
            ) {

                clearInterval(waiting);

                openGroups(invitation);

            } else if (attempts >= 30) {

                clearInterval(waiting);
            }

        }, 500);
    }

    console.log("Twiggy Genie group interface loaded.");

})();