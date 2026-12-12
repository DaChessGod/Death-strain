import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "engine"), str(ROOT)]

from deathstrain.mortality import MortalityAssumptions, normalisation, trait_multiplier
from deathstrain.population import CONDITION_ORDER
from deathstrain.state import CONDITION_FLAGS, rng_for
from deathstrain.population import draw_population
from loaders.traits import load_population_assumptions

HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Death Strain: population explorer</title>
<style>
body{font:14px system-ui,sans-serif;margin:0;background:#f6f6f4;color:#222}
header{padding:12px 20px;background:#222;color:#fff}
main{display:flex;gap:20px;padding:16px}
#side{width:260px;flex:none;background:#fff;padding:14px;border-radius:8px}
#charts{flex:1;display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}
.card{background:#fff;border-radius:8px;padding:10px 12px}
.card h3{margin:0 0 6px;font-size:13px}
.row{display:flex;align-items:center;gap:6px;font-size:12px;margin:2px 0}
.lab{width:96px;flex:none}.bar{height:12px;background:#3b82f6;border-radius:2px}.val{color:#666}
.bar.m{background:#e11d48}
label{display:block;margin:6px 0}select,input[type=number]{width:100%}
#stats{font-size:15px;line-height:1.5}
small{color:#777}
</style></head><body>
<header><b>Population explorer</b> &nbsp; <small id="meta" style="color:#bbb"></small></header>
<main><div id="side">
<div id="stats"></div><hr>
<label>Sex<select id="f_sex"><option value="">All</option><option value="0">Male</option><option value="1">Female</option></select></label>
<label>Age from <input type="number" id="f_a0" value="18" min="18" max="120"></label>
<label>Age to <input type="number" id="f_a1" value="120" min="18" max="120"></label>
<label>Smoker<select id="f_smoker"><option value="">All</option><option value="1">Yes</option><option value="0">No</option></select></label>
<label>HIV<select id="f_hiv"><option value="">All</option><option value="1">Positive</option><option value="0">Negative</option></select></label>
<label>Income band<select id="f_income"><option value="">All</option></select></label>
<label>BMI band<select id="f_bmi"><option value="">All</option></select></label>
<label>Occupation<select id="f_occ"><option value="">All</option></select></label>
<label>Education<select id="f_edu"><option value="">All</option></select></label>
<label>Condition<select id="f_cond"><option value="">All</option></select></label>
<small>Red bars show the average trait mortality multiplier in each group (1.0 = average for age and sex). Frailty is hidden in the real game; shown here for exploring.</small>
</div><div id="charts"></div></main>
<script>
const D=__DATA__;const N=D.age.length;
const L={income:["1 (lowest)","2","3","4","5 (highest)"],bmi:["Underweight","Normal","Overweight","Obese","Severely obese"],occ:["1 office","2","3","4 hazardous"],edu:["None/primary","Some secondary","Matric","Diploma/degree"],dep:["0","1","2","3","4","5+"]};
function fill(id,labels,first){const s=document.getElementById(id);labels.forEach((l,i)=>{const o=document.createElement('option');o.value=i+first;o.textContent=l;s.appendChild(o)})}
fill('f_income',L.income,1);fill('f_bmi',L.bmi,1);fill('f_occ',L.occ,1);fill('f_edu',L.edu,1);
D.conds.forEach((c,i)=>{const o=document.createElement('option');o.value=D.flags[i];o.textContent=c.replace('_',' ');document.getElementById('f_cond').appendChild(o)});
document.getElementById('meta').textContent=N.toLocaleString()+' living adults, seed '+D.seed;
const v=id=>document.getElementById(id).value;
function pass(i){
 if(v('f_sex')!==''&&D.sex[i]!=v('f_sex'))return false;
 if(D.age[i]<+v('f_a0')||D.age[i]>=+v('f_a1')+1)return false;
 if(v('f_smoker')!==''&&D.smoker[i]!=v('f_smoker'))return false;
 if(v('f_hiv')!==''&&D.hiv[i]!=v('f_hiv'))return false;
 if(v('f_income')!==''&&D.income[i]!=v('f_income'))return false;
 if(v('f_bmi')!==''&&D.bmi[i]!=v('f_bmi'))return false;
 if(v('f_occ')!==''&&D.occ[i]!=v('f_occ'))return false;
 if(v('f_edu')!==''&&D.edu[i]!=v('f_edu'))return false;
 if(v('f_cond')!==''&&!(D.cond[i]&+v('f_cond')))return false;
 return true}
function chart(title,labels,keyf,idx){
 const cnt=labels.map(()=>0),ms=labels.map(()=>0);
 idx.forEach(i=>{const k=keyf(i);if(k>=0&&k<labels.length){cnt[k]++;ms[k]+=D.mult[i]}});
 const mx=Math.max(1,...cnt);let h='<div class="card"><h3>'+title+'</h3>';
 labels.forEach((l,k)=>{const m=cnt[k]?ms[k]/cnt[k]:0;
  h+='<div class="row"><span class="lab">'+l+'</span><div class="bar" style="width:'+(cnt[k]/mx*120)+'px"></div><span class="val">'+(idx.length?(cnt[k]/idx.length*100).toFixed(1):0)+'%</span>'
  +'<div class="bar m" style="width:'+Math.min(m*25,80)+'px"></div><span class="val">'+m.toFixed(2)+'</span></div>'});
 return h+'</div>'}
function render(){
 const idx=[];for(let i=0;i<N;i++)if(pass(i))idx.push(i);
 const n=idx.length,mean=a=>n?idx.reduce((s,i)=>s+a[i],0)/n:0;
 document.getElementById('stats').innerHTML='<b>'+n.toLocaleString()+'</b> people ('+(n/N*100).toFixed(1)+'%)<br>mean age '+mean(D.age).toFixed(1)
  +'<br>mean trait multiplier <b>'+mean(D.mult).toFixed(3)+'</b><br>mean frailty '+mean(D.frailty).toFixed(3);
 const ab=[],al=[];for(let a=18;a<100;a+=5){al.push(a+'-'+(a+4));}
 const html=[
  chart('Age',al,i=>Math.min(Math.floor((D.age[i]-18)/5),al.length-1),idx),
  chart('Sex',['Male','Female'],i=>D.sex[i],idx),
  chart('Income band',L.income,i=>D.income[i]-1,idx),
  chart('Smoker',['No','Yes'],i=>D.smoker[i],idx),
  chart('BMI band',L.bmi,i=>D.bmi[i]-1,idx),
  chart('HIV',['Negative','Positive'],i=>D.hiv[i],idx),
  chart('Occupation',L.occ,i=>D.occ[i]-1,idx),
  chart('Education',L.edu,i=>D.edu[i]-1,idx),
  chart('Dependants',L.dep,i=>D.dep[i],idx),
  chart('Home loan',['No','Yes'],i=>D.loan[i],idx),
  chart('Number of conditions',['0','1','2','3+'],i=>{let c=0,b=D.cond[i];while(b){c+=b&1;b>>=1}return Math.min(c,3)},idx)
 ];
 D.conds.forEach((c,j)=>html.push(chart(c.replace('_',' '),['No','Yes'],i=>(D.cond[i]&D.flags[j])?1:0,idx)));
 document.getElementById('charts').innerHTML=html.join('')}
document.querySelectorAll('#side select,#side input').forEach(e=>e.addEventListener('input',render));
render();
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", default=str(ROOT / "_site" / "explore_population.html"))
    a = ap.parse_args()

    pop = draw_population(a.n, load_population_assumptions(), rng_for(a.seed, 0, "population"))
    ma = MortalityAssumptions()
    mult = trait_multiplier(pop, 0.0, ma, normalisation(pop, 0.0, ma))
    r = lambda x, d=2: [round(float(v), d) for v in x]
    ii = lambda x: [int(v) for v in x]
    data = {
        "seed": a.seed,
        "conds": list(CONDITION_ORDER),
        "flags": [CONDITION_FLAGS[c] for c in CONDITION_ORDER],
        "age": r(pop.age(0.0), 1), "sex": ii(pop.sex), "income": ii(pop.income_band),
        "smoker": ii(pop.smoker), "bmi": ii(pop.bmi_band), "cond": ii(pop.conditions),
        "hiv": ii(pop.hiv), "occ": ii(pop.occupation_class), "edu": ii(pop.education),
        "dep": ii(pop.dependants), "loan": ii(pop.home_loan),
        "mult": r(mult, 3), "frailty": r(pop.frailty, 3),
    }
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(HTML.replace("__DATA__", json.dumps(data, separators=(",", ":"))), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
