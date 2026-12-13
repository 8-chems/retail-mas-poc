import json,pathlib
here=pathlib.Path(__file__).parent
def w(n,o): (here/n).write_text(json.dumps(o,indent=1))
w("stations.json",{m:{"process":p,"eur_per_hour":c} for m,p,c in [("PICK-1","picking",60),("PICK-2","picking",38),("LABEL-1","labelling",45),("LABEL-2","labelling",32),("DOCK-1","loading",30),("DOCK-2","loading",24)]})
w("employees.json",{"E1":["picking"],"E2":["picking","labelling"],"E3":["labelling","loading"],"E4":["picking","loading"]})
P,L,D="picking","labelling","loading"
def op(p,a,b): k={P:"PICK",L:"LABEL",D:"DOCK"}[p]; return {"process":p,"minutes":{k+"-1":a,k+"-2":b}}
O=[("P1","Paris store",360,3,[op(P,90,120),op(L,60,80),op(D,60,80)]),
("P2","Lyon store",480,2,[op(P,120,150),op(L,45,60),op(D,90,110)]),
("P3","Lille store",600,1,[op(L,60,90),op(P,60,90),op(D,45,60)]),
("P4","Nantes store",420,2,[op(P,60,75),op(D,60,75)]),
("P5","Online shop",540,3,[op(P,75,100),op(L,75,100),op(D,45,60)])]
w("orders.json",[{"id":i,"customer":c,"due_min_after_0800":d,"weight":g,"operations":[{"id":f"O{i[1]}{k+1}",**o} for k,o in enumerate(r)]} for i,c,d,g,r in O])
