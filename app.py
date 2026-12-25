"""FastAPI REST + SSE chat + Streamable HTTP MCP endpoint."""
import asyncio, json, os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, FileResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import commerce as c
import group_orders as groups
import group_payments as group_payment
import payment_resilience as resilience
from mcp_server import mcp
from agent import run

ROOT=Path(__file__).resolve().parent
mcp_app=mcp.streamable_http_app()
@asynccontextmanager
async def lifespan(app):

    c.init_db()

    groups.init_db()

    async with mcp.session_manager.run():
        yield
app=FastAPI(title="Twiggy Genie",version="0.1.0",lifespan=lifespan)
security=HTTPBearer(auto_error=False)
locks={}
def current(credentials: Annotated[HTTPAuthorizationCredentials|None,Depends(security)]):
    if not credentials:raise HTTPException(401,"Bearer token required")
    uid=c.authenticate(credentials.credentials)
    if not uid: raise HTTPException(401,"Invalid or expired token")
    return uid,credentials.credentials
Auth=Annotated[tuple[str,str],Depends(current)]
@app.exception_handler(c.RuleError)
async def rule_error(request,exc):
    return JSONResponse(status_code=400,content={"detail":str(exc)})
class Register(BaseModel):
    email:str
    password:str
    profile:c.Profile
class Login(BaseModel):
    email:str
    password:str
class CartInput(BaseModel):
    dish_id:str
    quantity:int=Field(1,ge=0,le=100)
    replace:bool=False
class PreviewInput(BaseModel):
    acknowledge_high_total:bool=False
class Confirm(BaseModel):
    confirmation_id:str
class ChatInput(BaseModel):
    message:str=Field(min_length=1,max_length=1500)
@app.get("/health")
def health():return {"status":"ok","restaurants":len(c.RESTAURANTS),"dishes":len(c.DISHES)}
@app.post("/api/eval/token")
def eval_token(profile:c.Profile):
    if os.getenv("ENABLE_EVAL_TOKENS","true").lower()!="true":raise HTTPException(403,"Evaluation registration disabled")
    return c.register(profile)
@app.post("/api/auth/register")
def register(body:Register):return c.register(body.profile,body.email,body.password)
@app.post("/api/auth/login")
def login(body:Login):return c.login(body.email,body.password)
@app.get("/api/profile")
def get_profile(a:Auth):return c.profile(a[0])|{"user_id":a[0]}
@app.put("/api/profile")
def update_profile(body:c.Profile,a:Auth):return c.update_profile(a[0],body)
@app.get("/api/restaurants")
def restaurants(a:Auth,city:str|None=None,cuisine:str|None=None,diet:c.DIETS|None=None,max_price:int|None=None,min_rating:float|None=None,max_eta_minutes:int|None=None,query:str|None=None,restaurant_name:str|None=None,exclude_allergens:str|None=None,min_spice:int|None=None,max_spice:int|None=None,limit:int=10):
    return {"restaurants":c.search_restaurants(a[0],city,cuisine,diet,max_price,min_rating,max_eta_minutes,exclude_allergens.split(",") if exclude_allergens else [],min_spice,max_spice,query,restaurant_name,limit)}
@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id:str,a:Auth):return c.get_menu(a[0],restaurant_id)
@app.get("/api/cart")
def view_cart(a:Auth):return c.view_cart(a[0])
@app.post("/api/cart")
def add_cart(body:CartInput,a:Auth):return c.add_to_cart(a[0],body.dish_id,body.quantity,body.replace)
@app.post("/api/orders/preview")
def preview(body:PreviewInput,a:Auth):return c.preview_order(a[0],body.acknowledge_high_total)
@app.post("/api/orders")
def place(body:Confirm,a:Auth):return c.place_order(a[0],body.confirmation_id)
@app.get("/api/orders")
def orders(a:Auth):return c.orders(a[0])
@app.get("/api/orders/{order_id}")
def track(order_id:str,a:Auth):return c.track_order(a[0],order_id)
@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id:str,a:Auth):return c.cancel_order(a[0],order_id)
@app.get("/api/orders/{order_id}/events")
async def order_events(order_id:str,a:Auth):
    c.track_order(a[0],order_id)
    async def events():
        previous=None
        while True:
            item=c.track_order(a[0],order_id)
            if item["status"]!=previous:
                yield "data: "+json.dumps(item)+"\n\n"
                previous=item["status"]
            if previous in ("DELIVERED","CANCELLED"):break
            await asyncio.sleep(2)
    return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})
@app.post("/api/chat")
async def chat(body:ChatInput,a:Auth):
    """SSE: tool trace as it runs, final reply as incremental deltas, structured final result."""
    q=asyncio.Queue()
    endpoint=os.getenv("INTERNAL_MCP_URL","http://127.0.0.1:"+os.getenv("PORT","8000")+"/mcp")
    async def emit(event):await q.put(event)
    async def work():
        try:
            async with locks.setdefault(a[0],asyncio.Lock()):
                result=await run(a[0],a[1],body.message,endpoint,emit)
            for word in result["reply"].split(" "):
                await emit({"type":"delta","text":word+" "})
                await asyncio.sleep(.018)
            await emit({"type":"done","result":result})
        except Exception:
            import logging
            logging.exception("Genie turn failed")
            await emit({"type":"error","message":"Genie could not complete this request. Check server logs and MCP configuration."})
        finally:await q.put(None)
    task=asyncio.create_task(work())
    async def events():
        try:
            while True:
                item=await q.get()
                if item is None:break
                yield "data: "+json.dumps(item,ensure_ascii=False)+"\n\n"
        finally:
            if not task.done():task.cancel()
    return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})
@app.get("/",include_in_schema=False)
def index():return FileResponse(ROOT/"web/index.html")
app.mount("/assets",StaticFiles(directory=ROOT/"web"),name="assets")
# ==================================================
# TWIGGY GENIE - RAZORPAY PAYMENT ENDPOINTS
# ==================================================

import payments as payment_gateway
import payment_checkout as payment_service


class PaymentStartInput(BaseModel):

    confirmation_id: str = Field(
        min_length=1,
        max_length=128
    )


class PaymentVerifyInput(BaseModel):

    attempt_id: str = Field(
        pattern=r"^[a-f0-9]{32}$"
    )

    razorpay_order_id: str = Field(
        min_length=7,
        max_length=100,
        pattern=r"^order_[A-Za-z0-9]+$"
    )

    razorpay_payment_id: str = Field(
        min_length=5,
        max_length=100,
        pattern=r"^pay_[A-Za-z0-9]+$"
    )

    razorpay_signature: str = Field(
        pattern=r"^[a-fA-F0-9]{64}$"
    )


# ==================================================
# HANDLE PAYMENT ERRORS
# ==================================================

@app.exception_handler(payment_gateway.PaymentError)
async def payment_error_handler(request, exc):

    return JSONResponse(
        status_code=400,
        content={
            "detail": str(exc)
        }
    )


# ==================================================
# PAYMENT CONFIGURATION
# ==================================================

@app.get("/api/payments/config")
def payment_configuration(a: Auth):

    mode = payment_service.payment_mode()

    return {
        "mode": mode,
        "is_test": mode == "razorpay_test",
        "currency": "INR"
    }


# ==================================================
# CREATE PAYMENT
# ==================================================

@app.post("/api/payments/start")
def start_razorpay_payment(
    body: PaymentStartInput,
    a: Auth
):

    uid = a[0]

    return payment_service.start_payment(
        uid,
        body.confirmation_id
    )


# ==================================================
# GET PENDING PAYMENT
# ==================================================

@app.get("/api/payments/pending")
def get_pending_payment(a: Auth):

    uid = a[0]

    return {
        "pending": payment_service.pending_payment(uid)
    }


# ==================================================
# VERIFY PAYMENT AND PLACE ORDER
# ==================================================

@app.post("/api/payments/verify")
def verify_razorpay_payment(
    body: PaymentVerifyInput,
    a: Auth
):

    uid = a[0]

    order = payment_service.confirm_payment(
        uid=uid,
        attempt_id=body.attempt_id,
        order_id=body.razorpay_order_id,
        payment_id=body.razorpay_payment_id,
        signature=body.razorpay_signature
    )

    return {
        "verified": True,
        "message": (
            "Test payment verified. "
            "Simulated food order placed successfully."
        ),
        "order": order,
        "cart": c.view_cart(uid),
        "mode": "test"
    }
# ==================================================
# TWIGGY GENIE - GROUP ORDER API
# ==================================================

class GroupMemberInput(BaseModel):

    name: str = Field(min_length=1, max_length=40)

    allergens: list[str] = Field(
        default_factory=list,
        max_length=7
    )

    allergy_confirmed: bool


class GroupCreateInput(GroupMemberInput):

    budget: int = Field(ge=1, le=100000, strict=True)

    restaurant_id: str = Field(
        pattern=r"^R\d{3}$"
    )


class GroupItemInput(BaseModel):

    dish_id: str = Field(min_length=1, max_length=30)

    quantity: int = Field(ge=0, le=100)


class GroupLockInput(BaseModel):

    locked: bool


# CREATE GROUP

@app.post("/api/groups")
def create_group(body: GroupCreateInput, a: Auth):

    return groups.create_group(
        a[0],
        body.restaurant_id,
        body.name,
        body.allergens,
        body.allergy_confirmed,
        body.budget
    )


# LIST GROUPS

@app.get("/api/groups")
def list_groups(a: Auth):

    return {
        "groups": groups.list_groups(a[0])
    }


# JOIN GROUP

@app.post("/api/groups/{group_id}/join")
def join_group(
    group_id: str,
    body: GroupMemberInput,
    a: Auth
):

    return groups.join_group(
        a[0],
        group_id,
        body.name,
        body.allergens,
        body.allergy_confirmed
    )


# VIEW GROUP

@app.get("/api/groups/{group_id}")
def get_group(group_id: str, a: Auth):

    return groups.get_group(
        a[0],
        group_id
    )


# GROUP MENU

@app.get("/api/groups/{group_id}/menu")
def group_menu(group_id: str, a: Auth):

    return groups.get_menu(
        a[0],
        group_id
    )


# UPDATE GROUP CART

@app.put("/api/groups/{group_id}/items")
def update_group_item(
    group_id: str,
    body: GroupItemInput,
    a: Auth
):

    return groups.set_item(
        a[0],
        group_id,
        body.dish_id,
        body.quantity
    )


# LOCK OR UNLOCK GROUP

@app.post("/api/groups/{group_id}/lock")
def lock_group(
    group_id: str,
    body: GroupLockInput,
    a: Auth
):

    return groups.set_locked(
        a[0],
        group_id,
        body.locked
    )

class GroupRestaurantInput(BaseModel):

    budget: int = Field(ge=1, le=100000, strict=True)

    allergens: list[str] = Field(default_factory=list)

    allergy_confirmed: bool = False


@app.post("/api/group-restaurants")
def group_restaurants(body: GroupRestaurantInput, a: Auth):

    return groups.eligible_restaurants(
        a[0],
        body.allergens,
        body.allergy_confirmed,
        body.budget
    )



class GroupBudgetInput(BaseModel):
    budget: int = Field(ge=1, le=100000, strict=True)

class GroupPaymentStartInput(BaseModel):
    quote_id: str = Field(min_length=1, max_length=128)
    acknowledge_high_total: bool = False

@app.put("/api/groups/{group_id}/budget")
def group_budget(group_id: str, body: GroupBudgetInput, a: Auth):
    return groups.set_budget(a[0], group_id, body.budget)

@app.delete("/api/groups/{group_id}")
def delete_group(group_id: str, a: Auth):
    return groups.delete_group(a[0], group_id)

@app.post("/api/groups/{group_id}/leave")
def leave_group(group_id: str, a: Auth):
    return groups.leave_group(a[0], group_id)

@app.post("/api/groups/{group_id}/checkout/preview")
def group_preview(group_id: str, a: Auth):
    return group_payment.preview(a[0], group_id)

@app.post("/api/groups/{group_id}/checkout/start")
def group_start(group_id: str, body: GroupPaymentStartInput, a: Auth):
    return group_payment.start(a[0], group_id, body.quote_id, body.acknowledge_high_total)

@app.get("/api/groups/{group_id}/checkout/pending")
def group_pending(group_id: str, a: Auth):
    return group_payment.pending(a[0], group_id)

@app.post("/api/groups/{group_id}/checkout/verify")
def group_verify(group_id: str, body: PaymentVerifyInput, a: Auth):
    order = group_payment.verify(a[0], group_id, body.attempt_id, body.razorpay_order_id,
                                 body.razorpay_payment_id, body.razorpay_signature)
    return {"verified": True, "order": order}

@app.post("/api/groups/{group_id}/checkout/recover")
def group_recover(group_id: str, a: Auth):
    return group_payment.recover(a[0], group_id)


class DemoPersonalInput(BaseModel):
    confirmation_id: str = Field(min_length=1,max_length=128)
    confirmed: bool = False

class DemoGroupInput(GroupPaymentStartInput):
    confirmed: bool = False

@app.get("/api/payments/options")
def payment_options(a: Auth):
    return resilience.personal_options(a[0])

@app.get("/api/payments/health")
def payment_health(a: Auth):
    return resilience.gateway_status()

@app.post("/api/payments/demo")
def demo_personal(body: DemoPersonalInput, a: Auth):
    return resilience.personal_demo(a[0],body.confirmation_id,body.confirmed)

@app.post("/api/payments/recover-creation")
def recover_personal(a: Auth):
    return resilience.recover_creation(a[0],"personal")

@app.post("/api/groups/{group_id}/checkout/demo")
def demo_group(group_id: str, body: DemoGroupInput, a: Auth):
    return resilience.group_demo(a[0],group_id,body.quote_id,body.acknowledge_high_total,body.confirmed)

app.mount("/",mcp_app)
