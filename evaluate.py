"""Repeatable evaluation against independently specified synthetic labels."""
import argparse, collections, json, statistics, tempfile, time, sqlite3
from pathlib import Path
from leadsentinel.models import normalize
from leadsentinel.store import CRM

ROOT=Path(__file__).parent
LABELS=['Hot','Warm','Cold']
def evaluate(dataset,mode,variant,progress=False,fail_on_api_error=False,recover_db=None,expected_model=None):
    matrix={k:{j:0 for j in LABELS} for k in LABELS};details=[];fields=[];runs=[]
    with tempfile.TemporaryDirectory() as directory:
        crm=CRM(Path(directory)/'eval.sqlite3')
        recovered={}
        if recover_db is not None:
            source=Path(recover_db).resolve()
            if not source.is_file():raise RuntimeError('Recovery database not found. Run normally to repeat both variants.')
            if mode!='live' or not expected_model:raise RuntimeError('Recovery requires the original live model.')
            # Back up committed data read-only; do not mutate the original crash database.
            old=sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)
            try:
                with crm.connect() as target:old.backup(target)
            finally:old.close()
            recovered={(r['source'],r['event_id']):json.loads(r['result']) for r in crm.table('events')}
            wanted={(e.source,e.event_id) for row in dataset for e in [normalize(row['source'],row['payload'])]}
            if set(recovered)!=wanted:raise RuntimeError('Recovery database does not contain the complete matching event set. Run normally.')
            if any(r['meta']['prompt']!=variant or r['meta']['model'] not in (expected_model,'policy') for r in recovered.values()):
                raise RuntimeError('Recovered prompt or model does not match the requested evaluation.')
            if not any(r['meta']['model']==expected_model for r in recovered.values()):
                raise RuntimeError('Recovery database has no matching live model results.')
        seen=set()
        for index,row in enumerate(dataset,1):
            e=normalize(row['source'],row['payload'])
            if recover_db is not None:
                key=(e.source,e.event_id)
                result={**recovered[key],'replay':key in seen}
                seen.add(key)
                latency=None # original per-event end-to-end timers were not persisted
            else:
                start=time.perf_counter();result=crm.process(e,variant,mode);latency=(time.perf_counter()-start)*1000
            if progress:
                print(f'{variant} {index:02}/{len(dataset)} {row["id"]}: {result["score"]} / {result["route"]}'+(' [fallback]' if result['meta'].get('fallback') else ''),flush=True)
            if fail_on_api_error and result['meta'].get('fallback') and any(str(x).startswith('HTTP_') for x in result['meta'].get('errors',[])):
                raise RuntimeError('Provider access or quota error: '+', '.join(result['meta']['errors'])+'. Evaluation not completed.')
            matrix[row['expected_score']][result['score']]+=1
            comparisons={k: (str(result['qualification'].get(k)).casefold()==str(v).casefold()) for k,v in row['expected_fields'].items()}
            fields+=list(comparisons.values())
            replay_ok=result['replay']==row['expected_replay']
            duplicate_ok=replay_ok and (row['expected_replay'] or result['duplicate_contact']==row['expected_duplicate'])
            details.append({'id':row['id'],'category':row['category'],'expected_score':row['expected_score'],'actual_score':result['score'],'expected_route':row['expected_route'],'actual_route':result['route'],'score_correct':result['score']==row['expected_score'],'route_correct':result['route']==row['expected_route'],'duplicate_correct':duplicate_ok,'field_matches':comparisons,'latency_ms':round(latency,3) if latency is not None else None,'meta':result['meta']})
            if not result['replay']:runs.append(result['meta'])
        counts={k:len(crm.table(k)) for k in ('leads','events','outbox','errors')}
        distinct=len({(x['lead_id'],x['kind']) for x in crm.table('outbox')})
        opted_ids={l['id'] for l in crm.table('leads') if l['status']=='Opted-out'}
        audit_invariants={'unique_outbox_actions':distinct==counts['outbox'],'no_pending_opted_out_messages':not any(x['lead_id'] in opted_ids and x['state']=='pending' for x in crm.table('outbox'))}
    metrics={}
    for c in LABELS:
        tp=matrix[c][c]; predicted=sum(matrix[k][c] for k in LABELS);actual=sum(matrix[c].values())
        metrics[c]={'precision':tp/predicted if predicted else 0,'recall':tp/actual if actual else 0}
    costs=[m['cost_usd'] for m in runs]
    return {'mode':mode,'variant':variant,'n':len(details),'accuracy':sum(d['score_correct'] for d in details)/len(details),'routing_accuracy':sum(d['route_correct'] for d in details)/len(details),'field_accuracy':sum(fields)/len(fields),'duplicate_accuracy':sum(d['duplicate_correct'] for d in details)/len(details),'matrix':matrix,'per_class':metrics,'mean_latency_ms':statistics.mean(d['latency_ms'] for d in details) if recover_db is None else None,'mean_qualification_latency_ms':statistics.mean(m['latency_ms'] for m in runs if m['model']!='policy'),'recovered_from_committed_events':recover_db is not None,'mean_cost_usd_per_event':sum(costs)/len(details) if all(x is not None for x in costs) else None,'counts':counts,'invariants':audit_invariants,'details':details,'model_names':sorted(set(m['model'] for m in runs if m['model']!='policy')),'provider_request_count':sum(m.get('request_count',0) for m in runs),'input_tokens':sum(m.get('input_tokens',0) for m in runs),'output_tokens':sum(m.get('output_tokens',0) for m in runs),'fallback_events':sum(bool(m.get('fallback')) for m in runs)}
def write_report(results,path):
    pct=lambda x:f'{100*x:.1f}%'
    text=['# LeadSentinel evaluation report','',f'Engine mode: **{results[0]["mode"]}**. Offline means deterministic test doubles, not live LLM results. Synthetic data only. The same evaluation sequence was replayed in two fresh databases.','', '| Variant | Score accuracy | Hot recall | Extraction | Routing | Dedup / replay | Mean latency ms | USD/event |','|---|---:|---:|---:|---:|---:|---:|---:|']
    for r in results:
        cost='unknown (pricing not provided)' if r['mean_cost_usd_per_event'] is None else f'{r["mean_cost_usd_per_event"]:.6f}'
        latency='not retained' if r['mean_latency_ms'] is None else f'{r["mean_latency_ms"]:.2f}'
        text.append(f'| {r["variant"]} | {pct(r["accuracy"])} | {pct(r["per_class"]["Hot"]["recall"])} | {pct(r["field_accuracy"])} | {pct(r["routing_accuracy"])} | {pct(r["duplicate_accuracy"])} | {latency} | {cost} |')
    for r in results:
        text.extend(['',f'## {r["variant"]} — confusion matrix',f'Models: {r.get("model_names",[])}. Provider calls: {r.get("provider_request_count",0)}. Input/output tokens: {r.get("input_tokens",0)}/{r.get("output_tokens",0)}. Latency includes all workflow operations and configured request pacing.','', '| Actual / predicted | Hot | Warm | Cold |','|---|---:|---:|---:|'])
        if r.get('recovered_from_committed_events'):
            text.insert(len(text)-2,'Recovered from committed SQLite event results after a Windows cleanup failure; original end-to-end event timing was not retained. All other metrics are recomputed from the saved data.\n')
        for k in LABELS:text.append('| '+k+' | '+' | '.join(str(r['matrix'][k][j]) for j in LABELS)+' |')
        text.extend(['','| Class | Precision | Recall |','|---|---:|---:|']+[f'| {k} | {pct(r["per_class"][k]["precision"])} | {pct(r["per_class"][k]["recall"])} |' for k in LABELS])
        text.extend(['',f'Mean qualification latency (non-policy, non-replay events; includes pacing/retries): {r["mean_qualification_latency_ms"]:.2f} ms.'])
        text.extend(['',f'Database counts: {r["counts"]}. Invariants: {r["invariants"]}. Fallback events: {r["fallback_events"]}.','','### Failure analysis',''])
        for d in r['details']:
            misses=[k for k,v in d['field_matches'].items() if not v]
            if not (d['score_correct'] and d['route_correct'] and d['duplicate_correct']) or misses:text.append(f'- {d["id"]} ({d["category"]}): score {d["actual_score"]} vs {d["expected_score"]}; route {d["actual_route"]} vs {d["expected_route"]}; field mismatches: {", ".join(misses) or "none"}.')
    text+=['','## Interpretation',('Offline v2 expands numeric shorthand, timeline phrases and explicit authority expressions. It is a deterministic comparison, not proof of prompt quality with a live model. Run both live prompts with identical model and dataset before final submission. Hot recall matters: unknown authority is not a veto; ambiguous leads ask questions, while detected injection or sensitive cases cannot automate regardless of score. The dataset is a small development set, not an independent holdout. Exact normalized field matches are used (semantic equivalence is not counted). Replays are included in workflow accuracy but do not incur another model invocation.' if results[0]['mode']=='offline' else 'Compare both prompts on the same live model and fixed 33-event development set. Inspect mismatches and fallback counts; distinguish provider errors from model errors. Latency includes rate pacing and retries. Reported token-based cost is an estimate, not a billing statement. Replay events and policy-only decisions may use zero API calls. This is a small development set, not a held-out production benchmark.')]
    path.write_text('\n'.join(text)+'\n',encoding='utf8')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--mode',choices=['offline','live'],default='offline');p.add_argument('--output',default=None);args=p.parse_args()
    data=json.loads((ROOT/'data/leads.json').read_text())
    output=Path(args.output or ROOT/'reports'/args.mode);output.mkdir(parents=True,exist_ok=True)
    results=[evaluate(data,args.mode,v,progress=args.mode=='live',fail_on_api_error=args.mode=='live') for v in ('v1','v2')]
    (output/'results.json').write_text(json.dumps(results,indent=2));write_report(results,output/'report.md')
    for r in results:print(r['variant'],r['n'],'score accuracy',round(r['accuracy'],3),'hot recall',round(r['per_class']['Hot']['recall'],3),'route',round(r['routing_accuracy'],3),'duplicates',round(r['duplicate_accuracy'],3))
