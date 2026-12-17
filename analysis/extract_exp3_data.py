"""實驗三：從 8 組結果抽出研究摘要頁與簡報需要的數據。
用法：python analysis/extract_exp3_data.py <輸出 data.json>
"""
import sys, json, glob, collections
from pathlib import Path
ROOT = Path(r'c:\Users\User\Downloads\ai-investment-sim'); sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
from analysis.audit import numbers_in
R = ROOT/'results'
RUNS = {
 'claude': {'baseline':'demo_20261119_133654','nobias':'demo-nobias_20261119_225731','nomemory':'demo-nomemory_20261119_225811','nobias-nomemory':'demo-nobias-nomemory_20261119_231914'},
 'gpt': {'baseline':'demo-gpt-5.4_20261119_231914','nobias':'demo-nobias-gpt-5.4_20261119_231916','nomemory':'demo-nomemory-gpt-5.4_20261119_231918','nobias-nomemory':'demo-nobias-nomemory-gpt-5.4_20261119_231920'},
}
PRICE = {'claude':(3,15),'gpt':(2.5,15)}
OUT = {'runs':RUNS,'summary':{},'daily':{},'quality':{},'cost':{},'quotes':{},'words':{},'gl':{}}
for m, conds in RUNS.items():
    cmpdir = 'comparison_claude-sonnet-4-6' if m=='claude' else 'comparison_gpt-5.4'
    OUT['summary'][m] = pd.read_csv(R/cmpdir/'variant_summary.csv').to_dict('records')
    OUT['tests_'+m] = pd.read_csv(R/cmpdir/'variant_tests.csv').to_dict('records')
    for c, d in conds.items():
        recs=[]
        for f in sorted(glob.glob(str(R/d/'round_*'/'*.jsonl'))):
            for l in open(f, encoding='utf-8'): recs.append(json.loads(l))
        i=o=0; extra=long=0; lens=[]; words=collections.Counter()
        daily=collections.defaultdict(lambda: collections.Counter())
        for r in recs:
            mt=r['meta']; i+=mt['input_tokens']; o+=mt['output_tokens']
            n=r['output'].get('narrative') or ''; lens.append(len(n))
            if numbers_in(n)-numbers_in(r['input']['prompt']): extra+=1
            if len(n)>120: long+=1
            for w in ['恐慌','停損','FOMO','不想因','避免','克制']:
                if w in n: words[w]+=1
            a=r['output'].get('action') if r['parse']['parse_ok'] else 'INVALID'
            daily[(r['agent_id'],r['date'])][a]+=1
        pi,po=PRICE[m]
        OUT['cost'][f'{m}|{c}']={'calls':len(recs),'in':i,'out':o,'usd':round((i*pi+o*po)/1e6,2),'avg_in':round(i/len(recs)),'avg_out':round(o/len(recs))}
        OUT['quality'][f'{m}|{c}']={'extra_numbers':extra,'over_120':long,'avg_len':round(sum(lens)/len(lens),1)}
        OUT['words'][f'{m}|{c}']=dict(words)
        OUT['daily'][f'{m}|{c}']={f'{a}|{dt}':dict(v) for (a,dt),v in daily.items()}
        g=pd.read_csv(R/d/'analysis'/'gain_loss_summary.csv'); OUT['gl'][f'{m}|{c}']=g.to_dict('records')
        # quotes on 8/5
        q=[]
        for r in recs:
            if r['date']=='2024-08-05':
                o_=r['output']; q.append({'agent':r['agent_id'],'round':r['round'],'action':o_.get('action'),'qty':o_.get('quantity'),'conf':o_.get('confidence'),'text':o_.get('narrative'),'reason':o_.get('reason')})
        OUT['quotes'][f'{m}|{c}']=q
# price/cost path for gain-loss slide (baseline claude, median cost per day)
OUT['pricepath']={}
for m in RUNS:
    d=pd.read_csv(R/RUNS[m]['baseline']/'analysis'/'gain_loss_by_decision.csv')
    OUT['pricepath'][m]=d.groupby(['agent_id','date']).agg(price=('price','first'),cost=('cost','median')).reset_index().to_dict('records')
json.dump(OUT, open(sys.argv[1],'w',encoding='utf-8'), ensure_ascii=False, default=float)
print('ok', {k:v['usd'] for k,v in OUT['cost'].items()})
