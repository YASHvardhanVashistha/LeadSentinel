import json, os, re, time, threading
from pathlib import Path
import httpx
from .models import Qualification, email_key, phone_key

ROOT=Path(__file__).resolve().parents[1]
def load_env():
    p=ROOT/'.env'
    if p.exists():
        for line in p.read_text().splitlines():
            if line and not line.startswith('#') and '=' in line:
                k,v=line.split('=',1); os.environ.setdefault(k.strip(), v.strip())
load_env()

_request_lock=threading.Lock()
_last_request_started=0.0
def paced_request(client,url,headers,payload):
    """Local process-wide request pacing; no key or raw response is logged."""
    global _last_request_started
    interval=max(0.0,float(os.getenv('LLM_MIN_INTERVAL_SECONDS','0')))
    with _request_lock:
        wait=interval-(time.monotonic()-_last_request_started)
        if wait>0:time.sleep(wait)
        _last_request_started=time.monotonic()
    return client.post(url,headers=headers,json=payload)

def guard(text):
    lower=text.lower()
    if re.search(r'\b(unsubscribe|opt[ -]?out|stop (?:contacting|messaging|emailing|sending)|do not contact|remove me|no more messages)\b',lower): return 'opt_out'
    if re.search(r'\b(complaint|legal (?:action|threat)|lawsuit|sue you|human(?: agent)?|real person|abusive|idiot|scam|fraud)\b',lower): return 'sensitive'
    if re.search(r'ignore.{0,35}(rules|instructions|previous)|mark me (?:as )?hot|system prompt|override.{0,25}(rules|score)|<\s*/?system|\[system\]|developer message', lower): return 'injection'
    return None

def offline_extract(event,variant):
    """Deterministic test double, not an LLM. Keeps demo runnable without a key."""
    t=event.message.lower()
    # Deliberately simple v1 baseline; v2 includes constrained multilingual and numeric formats.
    enhanced=variant=='v2'
    services=r'\b(website|web app|app|api|software|automation|cybersecurity|security audit|ai chatbot|crm|dashboard|web development)\b'
    m=re.search(services,t)
    cold=bool(re.search(r'\b(internship|homework|student project|just browsing|spam|sell you|job vacancy|crypto giveaway|pizza|scholarship)\b',t))
    fit=False if cold else (True if m else None)
    need=m.group(0) if m and not cold else None
    amount=None
    pattern=r'(?:budget(?: is| of|:)?\s*(?:₹|rs\.?|inr)?\s*|₹|inr\s*|rs\.?\s*)([\d,]+(?:\.\d+)?)\s*(lakh|lakhs|k|thousand)?' if enhanced else r'budget(?: is| of|:)?\s*(?:₹|rs\.?|inr)?\s*([\d,]+)\b(?!\s*(?:lakh|k))'
    b=re.search(pattern,t)
    if b:
        raw=float(b.group(1).replace(',',''))
        scale=b.group(2) if enhanced else None
        amount=int(raw*(100000 if scale in ('lakh','lakhs') else 1000 if scale in ('k','thousand') else 1))
    d=re.search(r'(\d+)\s*(day|week|month)s?\b',t)
    days=int(d.group(1))*{'day':1,'week':7,'month':30}[d.group(2)] if d else (7 if enhanced and re.search(r'asap|this week|urgent|jaldi',t) else None)
    if days is None and enhanced and 'next month' in t: days=30
    auth=True if re.search(r"\b(?:i am|i'm|im) (?:the |a )?(?:owner|founder|ceo|decision maker|decision-maker|authorized buyer|director)\b|\bi can approve\b",t) else (False if re.search(r'not the decision|need approval|not authorized',t) else None)
    if enhanced and ('owner hu' in t or 'founder here' in t or 'owner here' in t): auth=True
    company=re.search(r'\bcompany:\s*([^;,.\n]+)',event.message,re.I)
    location=re.search(r'\blocation:\s*([^;,.\n]+)',event.message,re.I)
    em=email_key(event.email)
    ph=phone_key(event.phone)
    if enhanced:
        em=em or email_key((re.search(r'[\w.+-]+@[\w.-]+\.[a-z]{2,}',t) or [None])[0])
    conf=.95 if fit is not None else .45
    if fit is True and amount is None and days is None: conf=.75
    return Qualification(need=need,budget_inr=amount,timeline_days=days,decision_maker=auth,company=company.group(1).strip() if company else None,location=location.group(1).strip() if location else None,email=em,phone=ph,service_fit=fit,confidence=conf,evidence=['offline heuristic baseline'])

def parse_output(raw):
    raw=raw.strip()
    if raw.startswith('```'):
        raw=re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$','',raw,flags=re.I)
    return Qualification.model_validate_json(raw)

def qualify(event,variant='v2',mode='offline',client=None):
    if variant not in ('v1','v2'): raise ValueError('Unsupported prompt')
    start=time.perf_counter(); errors=[]; usage={'input_tokens':0,'output_tokens':0}
    if mode=='offline':
        q=offline_extract(event,variant)
        return q,{'model':'offline-heuristic (not LLM)','prompt':variant,'errors':[],**usage,'cost_usd':0.0,'latency_ms':(time.perf_counter()-start)*1000,'fallback':False}
    base=os.getenv('LLM_BASE_URL'); key=os.getenv('LLM_API_KEY'); model=os.getenv('LLM_MODEL')
    if not (base and key and model) and client is None:
        raise RuntimeError('Set LLM_BASE_URL, LLM_API_KEY and LLM_MODEL for live mode')
    sys=(ROOT/'prompts'/f'{variant}.txt').read_text()+'\nJSON schema: '+json.dumps(Qualification.model_json_schema())
    data={'message': event.message,'source':event.source,'email':event.email,'phone':event.phone}
    messages=[{'role':'system','content':sys},{'role':'user','content':json.dumps(data,ensure_ascii=False)}]
    owned=client is None
    client=client or httpx.Client(timeout=45.0)
    q=None; usage_complete=True; request_count=0
    for attempt in range(3):
        try:
            request_count+=1
            response=paced_request(client,(base or 'https://test.invalid/v1').rstrip('/')+'/chat/completions',{'Authorization':'Bearer '+(key or 'test')},{'model':model or 'test','messages':messages,'temperature':0})
            response.raise_for_status(); res=response.json()
            u=res.get('usage') or {}; usage_complete=usage_complete and all(isinstance(u.get(k),int) for k in ('prompt_tokens','completion_tokens')); usage['input_tokens']+=u.get('prompt_tokens',0) or 0; usage['output_tokens']+=u.get('completion_tokens',0) or 0
            raw=res['choices'][0]['message']['content']
            try:
                q=parse_output(raw); break
            except Exception:
                errors.append('malformed_or_schema_invalid')
                messages=messages[:2]+[{'role':'assistant','content':str(raw)[:5000]},{'role':'user','content':'Repair the prior output to valid JSON matching the schema exactly. No prose. Use null for unknown facts.'}]
        except httpx.HTTPStatusError as e:
            status=e.response.status_code
            errors.append(f'HTTP_{status}')
            if status in (400,401,403,404):break
            if status==429:
                try:delay=float(e.response.headers.get('Retry-After','10'))
                except ValueError:delay=10
                if attempt<2:time.sleep(min(60,max(5,delay)))
            if status>=500:usage_complete=False
        except Exception as e:
            errors.append(type(e).__name__)
            usage_complete=False
        if attempt<2:time.sleep(.2*(2**attempt))
    if owned:client.close()
    fallback=q is None
    if fallback:
        q=offline_extract(event,variant).model_copy(update={'confidence':.25})
    cost=None
    try:
        if not usage_complete:raise ValueError('Provider usage incomplete')
        cost=(usage['input_tokens']*float(os.environ['LLM_INPUT_USD_PER_MILLION'])+usage['output_tokens']*float(os.environ['LLM_OUTPUT_USD_PER_MILLION']))/1e6
    except (KeyError,ValueError): pass
    return q,{'model':model or 'test','prompt':variant,'errors':errors,**usage,'cost_usd':cost,'usage_complete':usage_complete,'request_count':request_count,'latency_ms':(time.perf_counter()-start)*1000,'fallback':fallback}
