#!/usr/bin/env python3
"""Push notification when products were added to the list (runs every 15 minutes in GitHub Actions).

Finds items whose `at` (added / quantity raised) is newer than the last check, and sends one Web Push
per subscribed device. The device that added the items is not notified about its own additions.
Env: SUPABASE_URL, SUPABASE_SERVICE_KEY. VAPID keys are created on the first run and stored in public.push_keys.
"""
import os,sys,json,base64,time,urllib.parse
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import sync                      # reuse the Supabase REST helpers (sb, get_doc, put_doc, list_col)

SITE='https://issclub.github.io/home-shopping/'
VAPID_SUB='https://issclub.github.io'      # py_vapid accepts an https origin (no path) or mailto: as the contact
def b64u(b): return base64.urlsafe_b64encode(b).rstrip(b'=').decode()

def ensure_keys():
    """Return (vapid_instance, public_key_b64url). Generates a P-256 key pair on first run."""
    from py_vapid import Vapid
    from cryptography.hazmat.primitives import serialization
    rows=sync.sb('GET','push_keys?select=public_key,private_pem&id=eq.1') or []
    if rows and rows[0].get('private_pem'):
        v=Vapid.from_pem(rows[0]['private_pem'].encode()); return v,rows[0]['public_key']
    v=Vapid(); v.generate_keys()
    pem=v.private_pem().decode()
    pub=b64u(v.public_key.public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint))
    sync.sb('POST','push_keys?on_conflict=id',[{'id':1,'public_key':pub,'private_pem':pem}],prefer='resolution=merge-duplicates,return=minimal')
    print('VAPID keys created'); return v,pub

def when(d): return d.get('at') or d.get('ts') or 0

def message(items):
    names=[i['name']+(f" ×{i['qty']}" if (i.get('qty') or 1)>1 else '') for i in items]
    agent=all(i.get('by')=='agent' or i.get('av')=='agent' for i in items)
    head='הסוכן הוסיף' if agent else 'נוספו'
    if len(items)==1: body=(f"{'הסוכן הוסיף' if agent else 'נוסף'}: {names[0]}")
    else:
        body=f"{head} {len(items)} מוצרים: "+', '.join(names[:3])+(f" ועוד {len(items)-3}" if len(items)>3 else '')
    return {'title':'קניות הבית','body':body,'url':SITE+'#list'}

def send(webpush,vapid,sub,payload):
    return webpush(subscription_info=sub,data=json.dumps(payload,ensure_ascii=False),vapid_private_key=vapid,
                   vapid_claims={'sub':VAPID_SUB},ttl=24*3600)

def main(webpush=None,now_ms=None):
    if not sync.SB_URL or not sync.SB_KEY:
        print('SUPABASE_URL / SUPABASE_SERVICE_KEY not set - skipping'); return
    now_ms=now_ms or int(time.time()*1000)
    st=sync.get_doc('config','push') or {}
    last=st.get('lastCheck')
    vapid,pub=ensure_keys()
    if not last:                                   # first run: start counting from now, don't notify about the whole list
        sync.put_doc('config','push',{'lastCheck':now_ms}); print('initialised'); return
    new=[]
    for iid,d in (sync.list_col('items') or {}).items():
        d=d or {}
        if d.get('done') or when(d)<=last: continue
        new.append({**d,'id':iid})
    subs=sync.sb('GET','push_subs?select=endpoint,sub,device') or []
    sent=dead=0
    if new and subs:
        if webpush is None:
            from pywebpush import webpush as wp, WebPushException
            webpush=wp
        for s in subs:
            mine=[i for i in new if (i.get('av') or '')!=s['device']]    # not about what this device just added
            if not mine: continue
            try: send(webpush,vapid,s['sub'],message(sorted(mine,key=when))); sent+=1
            except Exception as e:
                code=getattr(getattr(e,'response',None),'status_code',None)
                if code in (404,410):                  # subscription gone (app removed / permission revoked)
                    sync.sb('DELETE','push_subs?endpoint=eq.'+urllib.parse.quote(s['endpoint'],safe=''),prefer='return=minimal'); dead+=1
                else: print('push failed:',str(e)[:160])
    sync.put_doc('config','push',{**st,'lastCheck':now_ms,'lastRun':sync.now(),'new':len(new),'sent':sent})
    print(f'new items: {len(new)}, devices: {len(subs)}, sent: {sent}, removed: {dead}')

if __name__=='__main__': main()
