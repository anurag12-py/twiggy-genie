"""Run against disposable SQLite and fake gateway, never the real .env or catalogue.
Run: python tests/test_group_checkout.py
"""
import contextlib
import hashlib
import hmac
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import types

ROOT = Path(__file__).resolve().parents[1]

def run():
    with tempfile.TemporaryDirectory(prefix="twiggy-group-test-") as tmp:
        root=Path(tmp)
        # Use the real project modules in a disposable test environment.
        for name in ("group_orders.py","group_payments.py","app.py","commerce.py","billing.py","payments.py","payment_checkout.py","recommendations.py","payment_resilience.py"):
            shutil.copy2(ROOT/name,root/name)
        (root/"web").mkdir()
        (root/"web"/"index.html").write_text("Twiggy test")
        data=root/"data"; data.mkdir()
        restaurants=[{"id":"R001","name":"Test Veg Kitchen","city":"Bengaluru","cuisine":"Indian",
                      "rating":4.5,"is_open":True,"lat":12.97,"lng":77.59}]
        specs=[("D1","Idli",100,"veg",[]),("D2","Soy noodles",60,"veg",["soy"]),
               ("D3","Nut rice",70,"veg",["tree_nut"]),("D4","Chicken",80,"nonveg",[]),
               ("D5","Paneer dish",200,"veg",["dairy"]),("D6","Test feast",2100,"veg",[])]
        dishes=[{"id":did,"name":name,"restaurant_id":"R001","price":price,"veg_type":veg,"allergens":allergens,
                 "jain_friendly":True,"prep_minutes":10,"spice_level":1,"rating":4.2}
                for did,name,price,veg,allergens in specs]
        meta=[{"restaurant_id":"R001","delivery_fee":20,"packaging_fee":10,"minimum_order":100,
               "offers":[{"active":True,"min_order":200,"discount_percent":10,"max_discount":50,"code":"TEST10"}]}]
        for name,value in [("restaurants.json",restaurants),("dishes.json",dishes),("restaurant_metadata.json",meta),
                           ("dish_metadata.json",[{"dish_id":d["id"],"is_available":True,"base_name":d["name"]} for d in dishes])]:
            (data/name).write_text(json.dumps(value))
        sys.path.insert(0,str(root))
        os.environ["TWIGGY_DB"]=str(root/"test.sqlite3")
        os.environ["TWIGGY_PAYMENT_MODE"]="razorpay_test"
        os.environ["TWIGGY_ENABLE_DEMO_FALLBACK"]="false"
        sys.modules["razorpay"]=types.SimpleNamespace(Client=lambda **kw:None)
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        @contextlib.asynccontextmanager
        async def mcp_session():
            yield
        sys.modules["mcp_server"]=types.SimpleNamespace(mcp=types.SimpleNamespace(
            streamable_http_app=lambda:FastAPI(),session_manager=types.SimpleNamespace(run=mcp_session)))
        sys.modules["agent"]=types.SimpleNamespace(run=None)
        sys.modules["food_context"]=types.SimpleNamespace()
        import commerce as c
        import group_orders as g
        import payments as gateway
        import app as api_module
        import payment_resilience as resilience
        orders={}; payments={}
        network={"available":True}
        def fake_get(key,secret,params):
            assert key=="rzp_test_mock" and secret=="not-real"
            if not network["available"]:return 403,{}
            return 200,{"items":[x for x in orders.values() if not params.get("receipt") or x.get("receipt")==params["receipt"]]}
        resilience.orders_get=fake_get
        gateway.get_credentials=lambda:("rzp_test_mock","not-real")
        def create_order(total,receipt):
            oid="order_"+str(len(orders)+1)
            orders[oid]={"id":oid,"amount":total*100,"currency":"INR","status":"created","amount_paid":0,"amount_due":total*100,"receipt":receipt}
            return {"key_id":"rzp_test_mock","razorpay_order_id":oid,"amount":total*100,"currency":"INR"}
        def capture(oid):
            order=orders[oid]
            pid="pay_"+str(len(payments)+1)
            payments[pid]={"id":pid,"order_id":oid,"amount":order["amount"],"currency":"INR","status":"captured","amount_refunded":0}
            order.update(status="paid",amount_paid=order["amount"],amount_due=0)
            return pid
        def sign(oid,pid):
            return hmac.new(b"not-real", (oid+"|"+pid).encode(), hashlib.sha256).hexdigest()
        gateway.create_test_order=create_order
        gateway.get_client=lambda:types.SimpleNamespace(
            order=types.SimpleNamespace(fetch=lambda oid:dict(orders[oid]),payment=lambda oid:{"items":[p for p in payments.values() if p["order_id"]==oid]}),
            payment=types.SimpleNamespace(fetch=lambda pid:dict(payments[pid])))
        c.init_db()
        # Legacy table migration with no automatic budget for prior rooms.
        with c.db() as con:
            con.execute("CREATE TABLE group_rooms(id TEXT PRIMARY KEY,host_uid TEXT NOT NULL REFERENCES users(id),restaurant_id TEXT NOT NULL,city TEXT NOT NULL,status TEXT NOT NULL CHECK(status IN ('open','locked')),expires REAL NOT NULL)")
        with TestClient(api_module.app) as client:
            host=c.register(c.Profile(budget=100))
            friend=c.register(c.Profile(budget=50))
            outsider=c.register(c.Profile())
            h,f,o=[{"Authorization":"Bearer "+x["token"]} for x in (host,friend,outsider)]
            h_uid=host["user_id"]; f_uid=friend["user_id"]
            c.set_state(h_uid,{"filters":{"diet":"veg","exclude_allergens":["soy"],"min_spice":5},"request_budget":75})
            c.set_state(f_uid,{"filters":{},"request_budget":30})
            def req(method,path,auth=h,body=None,expect=200):
                result=client.request(method,path,headers=auth,**({"json":body} if body is not None else {}))
                assert result.status_code==expect,(method,path,result.status_code,result.text)
                return result.json()
            with c.db() as con:
                con.execute("INSERT INTO group_rooms(id,host_uid,restaurant_id,city,status,expires) VALUES(?,?,?,?,?,?)",
                            ("legacy",h_uid,"R001","Bengaluru","open",time.time()+3600))
                con.execute("INSERT INTO group_members VALUES(?,?,?,?,?)",("legacy",h_uid,"Host","[]",time.time()))
            assert req("GET","/api/groups/legacy")["budget"] is None
            req("PUT","/api/groups/legacy/items",body={"dish_id":"D1","quantity":1},expect=400)
            req("PUT","/api/groups/legacy/budget",body={"budget":200})
            req("DELETE","/api/groups/legacy",f,expect=400)
            req("DELETE","/api/groups/legacy")
            print("PASS legacy migration, explicit budget, host-only deletion")
            profile_before=c.profile(h_uid)
            person={"name":"Host","allergens":["tree_nut"],"allergy_confirmed":True}
            req("POST","/api/group-restaurants",body=person,expect=422)
            opts=req("POST","/api/group-restaurants",body=person|{"budget":500})
            assert not req("POST","/api/group-restaurants",body=person|{"budget":100})["restaurants"]
            assert opts["restaurants"][0]["eligible_count"]==2 # idli, paneer; no soy/nuts/nonveg, no old spice filter.
            def create(budget=500):
                return req("POST","/api/groups",body=person|{"restaurant_id":"R001","budget":budget})["group_id"]
            gid=create(); base="/api/groups/"+gid
            assert req("GET",base)["budget"]==500
            req("GET",base,o,expect=400)
            req("POST",base+"/join",f,{"name":"Friend","allergens":["dairy"],"allergy_confirmed":True})
            menu=req("GET",base+"/menu",f)["dishes"]
            assert [x["id"] for x in menu if x["eligible"]]==["D1"]
            req("PUT",base+"/items",f,{"dish_id":"D2","quantity":1},400)
            req("PUT",base+"/items",f,{"dish_id":"D3","quantity":1},400)
            req("PUT",base+"/items",f,{"dish_id":"D5","quantity":1},400)
            req("PUT",base+"/items",f,{"dish_id":"D4","quantity":1},400)
            req("PUT",base+"/items",f,{"dish_id":"D1","quantity":2})
            r=req("PUT",base+"/items",h,{"dish_id":"D1","quantity":1})
            assert r["bill"]["total"]==300
            assert {m["name"]:m["food_subtotal"] for m in r["members"]}=={"Host":100,"Friend":200}
            req("PUT",base+"/items",f,{"dish_id":"D1","quantity":6},400)
            assert req("GET",base)["bill"]["total"]==300
            req("PUT",base+"/budget",f,{"budget":900},400)
            req("PUT",base+"/budget",h,{"budget":299},400)
            assert c.profile(h_uid)==profile_before
            print("PASS independent budget, exact billing, allergy/diet constraints, rollback, member subtotals")
            # Leave removes only one's own items.
            req("POST",base+"/leave",f)
            assert req("GET",base)["bill"]["total"]==130
            req("POST",base+"/join",f,{"name":"Friend","allergens":["dairy"],"allergy_confirmed":True})
            req("PUT",base+"/items",f,{"dish_id":"D1","quantity":2})
            # Host personal cart remains untouched even when group order costs more.
            with c.db() as con:
                con.execute("INSERT INTO carts VALUES(?,?,?)",(h_uid,"D1",1))
            req("POST",base+"/checkout/preview",f,expect=400)
            preview=req("POST",base+"/checkout/preview")
            assert preview["cart"]["total"]==300 and preview["group"]["status"]=="locked"
            req("PUT",base+"/items",f,{"dish_id":"D1","quantity":1},400)
            req("POST",base+"/lock",h,{"locked":False})
            req("POST",base+"/checkout/start",h,{"quote_id":preview["quote_id"]},400)
            preview=req("POST",base+"/checkout/preview")
            payment=req("POST",base+"/checkout/start",h,{"quote_id":preview["quote_id"]})
            assert payment["amount"]==30000
            assert req("POST",base+"/checkout/start",h,{"quote_id":preview["quote_id"]})==payment
            req("DELETE",base,h,expect=400); req("POST",base+"/leave",f,expect=400)
            req("POST",base+"/lock",h,{"locked":False},400)
            req("POST",base+"/checkout/recover",f,expect=400)
            assert req("POST",base+"/checkout/recover")["verified"] is False
            pid=capture(payment["razorpay_order_id"])
            payload={"attempt_id":payment["attempt_id"],"razorpay_order_id":payment["razorpay_order_id"],
                     "razorpay_payment_id":pid,"razorpay_signature":"b"*64}
            req("POST",base+"/checkout/verify",h,payload,400)
            payload["razorpay_signature"]=sign(payment["razorpay_order_id"],pid)
            result=req("POST",base+"/checkout/verify",h,payload)
            assert result["order"]["payment_status"]=="TEST_PAID"
            assert req("POST",base+"/checkout/verify",h,payload)["order"]["order_id"]==result["order"]["order_id"]
            assert req("GET",base,f)["status"]=="paid"
            assert len(c.orders(h_uid))==1 and not c.orders(f_uid)
            assert c.view_cart(h_uid)["items"][0]["id"]=="D1"
            print("PASS checkout lock, stale quote, host-only payment, signature, captured verification, no duplicate order, personal cart untouched")
            # A missing callback can be recovered from the gateway API.
            gid=create(); path="/api/groups/"+gid
            req("PUT",path+"/items",body={"dish_id":"D1","quantity":1})
            q=req("POST",path+"/checkout/preview")
            p=req("POST",path+"/checkout/start",body={"quote_id":q["quote_id"]})
            capture(p["razorpay_order_id"])
            assert req("POST",path+"/checkout/recover")["verified"]
            assert req("POST",path+"/checkout/recover")["verified"]
            assert len(c.orders(h_uid))==2
            print("PASS server recovery after lost browser callback")
            # High-value checkout needs additional approval.
            gid=create(3000); path="/api/groups/"+gid
            req("PUT",path+"/items",body={"dish_id":"D6","quantity":1})
            q=req("POST",path+"/checkout/preview")
            assert q["requires_high_total_ack"]
            req("POST",path+"/checkout/start",body={"quote_id":q["quote_id"]},expect=400)
            p=req("POST",path+"/checkout/start",body={"quote_id":q["quote_id"],"acknowledge_high_total":True})
            # New allergy blocks finalization of a previously approved cart.
            c.set_state(h_uid,{"filters":{"exclude_allergens":["gluten"]}})
            c.DISHES["D6"]["allergens"]=["gluten"]
            pid=capture(p["razorpay_order_id"])
            body={"attempt_id":p["attempt_id"],"razorpay_order_id":p["razorpay_order_id"],
                  "razorpay_payment_id":pid,"razorpay_signature":sign(p["razorpay_order_id"],pid)}
            req("POST",path+"/checkout/verify",body=body,expect=400)
            assert req("GET",path)["payment_status"]=="review_required"
            assert len(c.orders(h_uid))==2
            print("PASS high-value acknowledgement, revalidation after capture, manual reconciliation state")
            # Expired groups still appear and may be deleted.
            gid=create(); path="/api/groups/"+gid
            with c.db() as con: con.execute("UPDATE group_rooms SET expires=? WHERE id=?",(time.time()-1,gid))
            assert any(x["group_id"]==gid and x["status"]=="expired" for x in req("GET","/api/groups")["groups"])
            req("DELETE",path)
            print("PASS expired group cleanup")
            # Gateway unavailable: no attempt row, quote still valid, no order.
            gid=create(); path="/api/groups/"+gid
            req("PUT",path+"/items",body={"dish_id":"D1","quantity":1})
            q=req("POST",path+"/checkout/preview")
            assert not q["demo_enabled"]
            network["available"]=False
            assert not req("GET","/api/payments/health")["available"]
            req("POST",path+"/checkout/start",body={"quote_id":q["quote_id"]},expect=400)
            assert req("GET",path)["payment_status"] is None
            assert req("GET",path)["bill"]["total"]==130
            req("POST",path+"/checkout/demo",body={"quote_id":q["quote_id"],"confirmed":True},expect=400)
            os.environ["TWIGGY_ENABLE_DEMO_FALLBACK"]="true"
            req("POST",path+"/checkout/demo",f,{"quote_id":q["quote_id"],"confirmed":True},400)
            req("POST",path+"/checkout/demo",body={"quote_id":q["quote_id"],"confirmed":False},expect=400)
            # Actual demo checkout creates an explicitly unpaid order, no gateway order.
            before=len(orders)
            result=req("POST",path+"/checkout/demo",body={"quote_id":q["quote_id"],"confirmed":True})
            assert result["payment_status"]=="NOT_COLLECTED" and result["payment_mode"]=="simulation"
            assert req("POST",path+"/checkout/demo",body={"quote_id":q["quote_id"],"confirmed":True})["order_id"]==result["order_id"]
            assert len(orders)==before
            assert req("GET",path)["status"]=="simulated"
            req("POST",path+"/checkout/start",body={"quote_id":q["quote_id"]},expect=400)
            req("DELETE",path,expect=400)
            assert c.view_cart(h_uid)["items"][0]["id"]=="D1"
            print("PASS gateway denial creates no pending attempt, unpaid demo, duplicate and cross-flow prevention")
            # Personal preflight failure and explicit demo.
            req("POST","/api/cart",o,{"dish_id":"D1","quantity":1})
            pp=req("POST","/api/orders/preview",o,{})
            assert req("GET","/api/payments/options",o)["demo_available"]
            req("POST","/api/payments/start",o,{"confirmation_id":pp["confirmation_id"]},400)
            with c.db() as con:
                assert not con.execute("SELECT 1 FROM payment_attempts WHERE uid=?",(outsider["user_id"],)).fetchone()
            assert req("GET","/api/cart",o)["total"]==130
            req("POST","/api/payments/demo",o,{"confirmation_id":pp["confirmation_id"],"confirmed":False},400)
            po=req("POST","/api/payments/demo",o,{"confirmation_id":pp["confirmation_id"],"confirmed":True})
            assert po["payment_status"]=="NOT_COLLECTED"
            assert req("POST","/api/payments/demo",o,{"confirmation_id":pp["confirmation_id"],"confirmed":True})["order_id"]==po["order_id"]
            assert not req("GET","/api/cart",o)["items"]
            assert len(orders)==before
            print("PASS personal checkout outage, cart preservation, explicit unpaid simulation and idempotency")
            # Restore real test gateway and emulate missing order ID after a successful creation.
            network["available"]=True
            gid=create(); path="/api/groups/"+gid
            req("PUT",path+"/items",body={"dish_id":"D1","quantity":1})
            q=req("POST",path+"/checkout/preview")
            p=req("POST",path+"/checkout/start",body={"quote_id":q["quote_id"]})
            with c.db() as con:
                con.execute("UPDATE group_payment_attempts SET status='creation_unknown',razorpay_order_id=NULL WHERE group_id=?",(gid,))
            network["available"]=False
            req("POST",path+"/checkout/recover",expect=400)
            assert req("GET",path)["payment_status"]=="creation_unknown"
            req("POST",path+"/checkout/demo",body={"quote_id":q["quote_id"],"confirmed":True},expect=400)
            network["available"]=True
            recovered=req("POST",path+"/checkout/recover")
            assert recovered["pending"]["razorpay_order_id"]==p["razorpay_order_id"]
            assert not recovered["verified"]
            assert req("GET",path)["payment_status"]=="ready"
            # Existing payment is never replaced by a simulation.
            req("POST",path+"/checkout/demo",body={"quote_id":q["quote_id"],"confirmed":True},expect=400)
            print("PASS exact-receipt recovery without creating or collecting a new payment, pending attempt protects cart")
            # Personal real test checkout still works and demo cannot bypass a pending attempt.
            req("POST","/api/cart",o,{"dish_id":"D1","quantity":1})
            pp=req("POST","/api/orders/preview",o,{})
            p=req("POST","/api/payments/start",o,{"confirmation_id":pp["confirmation_id"]})
            assert not req("GET","/api/payments/options",o)["demo_available"]
            req("POST","/api/payments/demo",o,{"confirmation_id":pp["confirmation_id"],"confirmed":True},400)
            with c.db() as con:
                con.execute("UPDATE payment_attempts SET status='creation_unknown',razorpay_order_id=NULL WHERE id=?",(p["attempt_id"],))
            assert req("POST","/api/payments/recover-creation",o)["status"]=="ready"
            pid=capture(p["razorpay_order_id"])
            result=req("POST","/api/payments/verify",o,{"attempt_id":p["attempt_id"],"razorpay_order_id":p["razorpay_order_id"],
                        "razorpay_payment_id":pid,"razorpay_signature":sign(p["razorpay_order_id"],pid)})
            assert result["order"]["payment_status"]=="TEST_PAID"
            print("PASS functioning personal Razorpay test flow, receipt recovery and pending protection")
            # Explicit high-value acknowledgement enforced for simulated group checkout.
            vip=c.register(c.Profile())
            v={"Authorization":"Bearer "+vip["token"]}
            gid=req("POST","/api/groups",v,{"restaurant_id":"R001","name":"Demo Host","allergens":[],
                         "allergy_confirmed":True,"budget":3000})["group_id"]
            path="/api/groups/"+gid
            req("PUT",path+"/items",v,{"dish_id":"D6","quantity":1})
            q=req("POST",path+"/checkout/preview",v)
            assert q["requires_high_total_ack"]
            req("POST",path+"/checkout/demo",v,{"quote_id":q["quote_id"],"confirmed":True},400)
            assert req("POST",path+"/checkout/demo",v,{"quote_id":q["quote_id"],"confirmed":True,
                           "acknowledge_high_total":True})["payment_status"]=="NOT_COLLECTED"
            print("PASS high-value approval required for demo too")


        print("ALL GROUP CHECKOUT AND PAYMENT FALLBACK TESTS PASSED (fake gateway, disposable database).")

if __name__=="__main__":
    run()
