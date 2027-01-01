"""Temporary format probe; removed before review."""
import asyncio, csv, io, sys, collections, json
import httpx
from maplestats_mcp.shared.http import new_client
W="https://www150.statcan.gc.ca/n1/pub/61-517-x/"
P="https://donnees-data.tpsgc-pwgsc.gc.ca/ba1/pt-tp/pt-tp-"
async def main():
    c=new_client(timeout=120.0, follow_redirects=True)
    for u in ("2026001/ICOCD_ICOE.CSV","2026001/ICOCD_ICOF.CSV","2026001/ICOCD_PICF.CSV"):
        try:
            r=await c.get(W+u, headers={"Range":"bytes=0-2500"})
            print("ICO",u,r.status_code,dict(r.headers)); print(repr(r.content[:2500]))
            if r.status_code==206 and u.endswith("ICOE.CSV"):
                f=await c.get(W+u); b=f.content; print("FULL",f.status_code,len(b))
                for e in ("utf-8-sig","cp1252"):
                    try: t=b.decode(e); print("enc",e); break
                    except UnicodeDecodeError as x: print(e,x)
                rows=list(csv.DictReader(io.StringIO(t))); print(len(rows), list(rows[0]))
                for col in rows[0]:
                    cn=collections.Counter(x[col] for x in rows); print(col,len(cn),cn.most_common(12))
                for x in rows[:25]: print(json.dumps(x))
                for x in [x for x in rows if "LOBLAW" in (x.get("NAME") or "").upper()][:20]: print(json.dumps(x))
        except Exception as x: print("ERR",u,repr(x))
    try:
        r=await c.get(W+"61-517-x2026001-fra.htm"); print("FRPAGE",r.status_code,[l for l in r.text.splitlines() if "csv" in l.lower()][:10])
    except Exception as x: print("ERR",repr(x))
    for y in range(2003,2027):
        for s in ([""] if y>=2022 else ["-eng","-fra"]):
            try:
                r=await c.get(f"{P}{y}{s}.csv"); b=r.content
                try: t=b.decode("utf-8-sig"); e="utf8"
                except UnicodeDecodeError: t=b.decode("cp1252"); e="cp1252"
                rows=list(csv.DictReader(io.StringIO(t))); k=list(rows[0])
                n=next((q for q in k if q.startswith("Rcpt-nm")),None); a=next((q for q in k if q.startswith("Aggregate")),None); xp=next((q for q in k if q.startswith("Xpnd")),None)
                blank=[q for q in rows if not (q[n] or "").strip()]
                print("PT",y,s,r.status_code,len(b),e,len(rows),"blank",len(blank),"both",sum(1 for q in rows if xp and q[a] not in("","0") and q[xp] not in("","0")),k)
                print("   ",json.dumps(rows[0],ensure_ascii=False)[:500]); print("   ",json.dumps(next(q for q in rows if q[n].strip()),ensure_ascii=False)[:500])
                print("   amounts",collections.Counter("neg" if (q[a] or "").startswith("-") else "pos" if (q[a] or "").replace(".","").isdigit() else "odd:"+repr(q[a]) for q in rows).most_common(6))
            except Exception as x: print("ERR",y,s,repr(x))
    for q in ({"sort":"date_received desc nulls last","limit":"8","fields":"reference_number,date_received,minister,title_en,owner_org"},{"sort":"date_received asc","limit":"4","fields":"reference_number,date_received,minister,title_en"}):
        r=await c.get("https://open.canada.ca/data/en/api/3/action/datastore_search",params={"resource_id":"c55a2862-7ec4-462c-a844-22acab664812",**q}); print("QP",r.status_code,r.text[-2500:])
    r=await c.get("https://open.canada.ca/data/en/api/3/action/package_show",params={"id":"69bdc3eb-e919-4854-bc52-a435a3e19092"}); print("PKG",r.status_code,[x["url"] for x in r.json()["result"]["resources"]])
    return 0
if __name__=="__main__": sys.exit(asyncio.run(main()))
