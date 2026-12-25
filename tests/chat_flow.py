"""Multi-turn, auth, frontend route and confirmation test over actual API/MCP."""
import os,sys,secrets,httpx
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from evals import chat
base=os.getenv("TEST_BASE","http://127.0.0.1:8000")
with httpx.Client(trust_env=False,timeout=30) as h:
    assert h.get(base).status_code==200
    assert h.get(base+"/assets/app.js").status_code==200
    email=secrets.token_hex(8)+"@example.test";password="safe-demo-password"
    profile={"city":"Bengaluru","diet":"veg","budget":1500}
    signup=h.post(base+"/api/auth/register",json={"email":email,"password":password,"profile":profile});signup.raise_for_status()
    assert h.post(base+"/api/auth/login",json={"email":email,"password":"incorrect"}).status_code==400
    login=h.post(base+"/api/auth/login",json={"email":email,"password":password});login.raise_for_status()
    hd={"Authorization":"Bearer "+login.json()["token"]}
    one,_=chat(h,base,hd,"Order a spicy vegetarian dinner")
    two,_=chat(h,base,hd,"make it two")
    swap,_=chat(h,base,hd,"swap for something less spicy")
    assert one["action"]=="preview" and two["action"]=="preview" and two["cart"]["items"][0]["quantity"]==2
    assert swap["action"]=="preview" and all(x["spice_level"]<=2 for x in swap["cart"]["items"])
    assert not h.get(base+"/api/orders",headers=hd).json()
    declined,_=chat(h,base,hd,"no");assert declined["action"]=="declined"
    assert h.post(base+"/api/orders",headers=hd,json={"confirmation_id":swap["preview"]["confirmation_id"]}).status_code==400
    print("PASS: frontend routes, account signup/login, multi-turn quantity edit and mild swap, no pre-confirmation placement, decline invalidates preview.")
