import json,sys
sys.path.insert(0,'.')
from collections import Counter,defaultdict
from parse import table
WK='2026-11-30'
BAD={'','-','NA','NaN','#N/A','Agent_Missing','Agent Missing','Unassigned','#REF!'}
CITY={'bangalore':'Bangalore','chennai':'Chennai','delhi':'Delhi NCR','hyd':'Hyderabad','mumbai':'Mumbai','pune':'Pune'}
PM={'Leasing - Single':'SINGLE','SINGLE':'SINGLE','Leasing - EIP':'EIP','EIP':'EIP','EV_Leasing':'EV','EV':'EV','EV_D2O':'EV_D2O','D2O':'D2O','Own Now':'Own Now','Revenue Share':'Revenue Share','Fixed Pay':'Fixed Pay','EV_Revenue Share':'Revenue Share'}
allocs=table('allocs.json')
alloc_by=defaultdict(dict)
for r in allocs: alloc_by[r['city']][r['employee_id']]=r
res={}
for key,city in CITY.items():
    am=[(r+['']*5)[:5] for r in json.load(open(f'am_{key}.json'))['values']]
    ame={}; hist={}
    for r in am[1:]:
        ag=r[3].strip()
        if ag not in BAD and r[4].strip() not in BAD: ame[ag]=r[4].strip()
        if r[0]!=WK and ag not in BAD: hist[r[1]]=ag          # later rows = later weeks -> latest wins
    cur={r[1]:(i+1,r) for i,r in enumerate(am) if r[0]==WK}
    last=max(i for i,r in enumerate(am) if any(r))+1
    cm=[(r+['']*8)[:8] for r in json.load(open(f'cm_{key}.json'))['values'][3:] if r and len(r)>3 and r[3].startswith('ET')]
    loads=Counter(); tot=Counter(); cmag={}; cmprod={}
    for r in cm:
        ag=r[2].strip(); et=r[3].strip(); p=PM.get(r[7],r[7]); cmag[et]=ag; cmprod[et]=p
        if ag not in BAD: loads[(p,ag)]+=1; tot[ag]+=1
    active=set(tot)
    need={et:cmprod[et] for et,ag in cmag.items() if ag in BAD}
    out=[]; queue=[]
    for et,prod in need.items():
        m=cur.get(et)
        if m and m[1][3].strip() not in BAD: continue          # mapping already has agent (sheet formula issue)
        a=alloc_by[city].get(et)
        if city=='Hyderabad' and a and a['username'] in active: out.append([et,prod,a['username'],'hyd join user']); continue
        h=hist.get(et)
        if not a and h and h in active: out.append([et,prod,h,'carry forward']); continue
        queue.append((a['adt'] if a else '9999',et,prod))
    queue.sort()
    for adt,et,prod in queue:
        pool=[g for (p,g),n in loads.items() if p==prod and n>=10]; basis='prod'
        if not pool: pool=[g for g,n in tot.items() if n>=10]; basis='city'
        if not pool: out.append([et,prod,'','no agent']); continue
        cnt=(lambda g: loads[(prod,g)]) if basis=='prod' else (lambda g: tot[g])
        best=min(pool,key=lambda g:(cnt(g),g)); loads[(prod,best)]+=1; tot[best]+=1
        out.append([et,prod,best,'level-up '+basis+(' >165' if tot[best]>165 else '')])
    fills=[]; apps=[]
    for et,prod,ag,how in out:
        if not ag: continue
        e=ame.get(ag,ag)
        if et in cur: fills.append((cur[et][0],ag,e))
        else: apps.append([WK,et,prod,ag,e])
    res[key]={'fills':fills,'apps':apps,'last':last,'out':out}
    hows=Counter(o[3].split(' >')[0] for o in out); over=sum(1 for o in out if '>165' in o[3])
    print(f"{city}: need {len(need)} -> mapped {len(out)} {dict(hows)} | over165 {over} | fill {len(fills)} append {len(apps)} at row {last+1} | top {Counter(o[2] for o in out).most_common(3)}")
json.dump(res,open('res.json','w'))
