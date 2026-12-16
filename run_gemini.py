"""Run the required live Gemini evaluation; API key is never printed or stored."""
import argparse
import getpass
import json
import os
import sys
from datetime import datetime,timezone
from pathlib import Path
from evaluate import evaluate,write_report
from leadsentinel.models import normalize
from leadsentinel.qualify import qualify

BASE_URL='https://generativelanguage.googleapis.com/v1beta/openai/'
DEFAULT_MODEL='gemini-3.5-flash-lite'
ROOT=Path(__file__).resolve().parent

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model',default=DEFAULT_MODEL)
    parser.add_argument('--rpm',type=int,default=6,help='Maximum request rate; keep below your project quota')
    parser.add_argument('--check',action='store_true',help='Only execute one schema-validated preflight request')
    parser.add_argument('--recover-v1-db',default=None,help='Recover a complete prior V1 run from its surviving SQLite file; only run V2 against Gemini')
    parser.add_argument('--output',default=None,help='New report directory; defaults to timestamped reports/live-*')
    args=parser.parse_args()
    if not 1<=args.rpm<=60:parser.error('--rpm must be from 1 to 60')
    print('Model:',args.model)
    print('Endpoint:',BASE_URL)
    print('This sends synthetic lead messages to Google. Verify your project quota and billing settings first.')
    if args.recover_v1_db and not Path(args.recover_v1_db).is_file():
        print('Recovery database not found. Run without --recover-v1-db to repeat both variants.');return 1
    print('Recovery run: V2 plus preflight, about 30 model requests.' if args.recover_v1_db else 'Full run: about 60 model requests plus one preflight; additional retry requests may occur.')
    if not args.check and input('Ready to run with your project quota/billing? [y/N] ').strip().lower()!='y':
        print('Cancelled; no API request made.');return 1
    key=os.environ.get('GEMINI_API_KEY') or getpass.getpass('Gemini API key (hidden): ').strip()
    if not key:print('No key provided.');return 1
    os.environ.update(LLM_BASE_URL=BASE_URL,LLM_API_KEY=key,LLM_MODEL=args.model,LLM_MIN_INTERVAL_SECONDS=str(60/args.rpm))
    try:
        event=normalize('website',{'submission_id':'preflight','email':'preflight@example.test','message':'Need a website. Budget INR 50000. I am the owner. In 7 days.'})
        q,meta=qualify(event,'v2','live')
        if meta['fallback']:
            print('Preflight failed; no live evaluation report created. Error categories:',', '.join(meta['errors']))
            print('Check key activation, project permissions, selected model, quota and network. Never share your key.')
            return 2
        print('Preflight succeeded: schema-validated result received from the configured model.')
        if args.check:return 0
        dataset=json.loads((ROOT/'data/leads.json').read_text(encoding='utf8'))
        output=Path(args.output) if args.output else ROOT/'reports'/('live-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
        if output.exists():
            print('Output directory already exists. Choose a new path to avoid overwriting results.');return 1
        output.mkdir(parents=True)
        results=[]
        for v in ('v1','v2'):
            recover=args.recover_v1_db if v=='v1' else None
            if recover:print('Recovering V1 from saved committed events (no model requests).')
            r=evaluate(dataset,'live',v,progress=True,fail_on_api_error=True,recover_db=recover,expected_model=args.model)
            results.append(r)
            (output/f'{v}-results.json').write_text(json.dumps(r,indent=2),encoding='utf8')
        (output/'results.json').write_text(json.dumps(results,indent=2),encoding='utf8')
        write_report(results,output/'report.md')
        print('Completed full live evaluation:',output)
        for r in results:
            print(f'{r["variant"]}: accuracy {r["accuracy"]:.1%}, Hot recall {r["per_class"]["Hot"]["recall"]:.1%}, fallbacks {r["fallback_events"]}')
        return 0
    except RuntimeError as exc:
        print('Evaluation stopped:',str(exc))
        print('No combined report produced. Any completed prompt variant is retained in its individual JSON file.')
        return 2
    finally:
        os.environ.pop('LLM_API_KEY',None)
if __name__=='__main__':
    sys.exit(main())
