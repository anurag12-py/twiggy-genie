"""Integration tests against a running app. Includes actual official SDK HTTP MCP client."""
import asyncio,os,sys,httpx
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import commerce as c
BASE=os.getenv("TEST_BASE","http://127.0.0.1:8000")
async def test():
  async with httpx.AsyncClient(trust_env=False,timeout=30) as h:
    async def user(p):
        r=await h.post(BASE+"/api/eval/token",json=p);r.raise_for_status();return r.json()["token"]
    def headers(t):return {"Authorization":"Bearer "+t}
    async def post(path,t,data):return await h.post(BASE+path,headers=headers(t),json=data)
    p={"city":"Bengaluru","diet":"veg","allergens":["peanut","dairy"],"budget":10000}
    t=await user(p);other=await user(p); profile=c.Profile.model_validate(p).model_dump()
    open_dishes=[d for d in c.DISHES.values() if c.RESTAURANTS[d["restaurant_id"]]["city"]=="Bengaluru" and c.RESTAURANTS[d["restaurant_id"]]["is_open"]]
    safe=next(d for d in open_dishes if c.compatible(d,profile))
    unsafe=next(d for d in open_dishes if d["veg_type"]=="nonveg")
    allergy=next(d for d in open_dishes if d["veg_type"]=="veg" and c.effective_allergens(d)&set(p["allergens"]))
    closed=next(d for d in c.DISHES.values() if not c.RESTAURANTS[d["restaurant_id"]]["is_open"] and c.RESTAURANTS[d["restaurant_id"]]["city"]=="Bengaluru")
    assert (await h.get(BASE+"/api/cart")).status_code==401
    async with httpx.AsyncClient(headers=headers(t),trust_env=False,timeout=30) as client:
      async with streamable_http_client(BASE+"/mcp",http_client=client) as (read,write,_):
       async with ClientSession(read,write) as session:
        await session.initialize()
        names={x.name for x in (await session.list_tools()).tools}
        assert names=={"search_restaurants","get_menu","add_to_cart","view_cart","preview_order","place_order","track_order","cancel_order"}
        async def call(name,args={},bad=False):
            r=await session.call_tool(name,args);assert bool(r.isError)==bad,(name,r)
            return r.structuredContent
        await call("add_to_cart",{"dish_id":unsafe["id"]},True)
        await call("add_to_cart",{"dish_id":allergy["id"]},True)
        await call("add_to_cart",{"dish_id":closed["id"]},True)
        await call("place_order",{"confirmation_id":"fake"},True)
        menu=await call("get_menu",{"restaurant_id":"R007"})
        assert "description" not in menu["restaurant"]
        await call("add_to_cart",{"dish_id":safe["id"]})
        preview=await call("preview_order")
        cid=preview["confirmation_id"];assert cid
        assert (await post("/api/orders",other,{"confirmation_id":cid})).status_code==400
        await call("add_to_cart",{"dish_id":safe["id"],"quantity":2,"replace":True})
        await call("place_order",{"confirmation_id":cid},True)
        fresh=await call("preview_order")
        order=await call("place_order",{"confirmation_id":fresh["confirmation_id"]})
        assert order["status"]=="PLACED"
        await call("place_order",{"confirmation_id":fresh["confirmation_id"]},True)
        assert (await h.get(BASE+"/api/orders/"+order["order_id"],headers=headers(other))).status_code==400
        assert (await h.get(BASE+"/api/cart",headers=headers(other))).json()["items"]==[]
        await call("track_order",{"order_id":order["order_id"]})
        await call("cancel_order",{"order_id":order["order_id"]})
        qty=2000//safe["price"]+1
        await call("add_to_cart",{"dish_id":safe["id"],"quantity":qty})
        await call("preview_order",{"acknowledge_high_total":True},True)
        high=await call("preview_order");assert high["requires_high_total_ack"] and high["confirmation_id"] is None
        authorized=await call("preview_order",{"acknowledge_high_total":True})
        assert authorized["confirmation_id"]
        await call("place_order",{"confirmation_id":authorized["confirmation_id"]})
    low=await user(p|{"budget":1})
    assert (await post("/api/cart",low,{"dish_id":safe["id"]})).status_code==400
    assert (await h.get(BASE+"/api/cart",headers=headers(low))).json()["total"]==0
    print("PASS: real MCP SDK transport, eight tool schemas, authentication, diet/allergens, closed restaurants, injected description exclusion, budget, user isolation, stale/replayed confirmation, high-value approval, tracking, cancellation.")
if __name__=="__main__":asyncio.run(test())
