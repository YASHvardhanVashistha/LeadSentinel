import datetime as dt, json, os, re, sqlite3, time, uuid
from pathlib import Path
from contextlib import contextmanager
from .models import Qualification,email_key,phone_key
from .qualify import qualify,guard
from .scoring import score,route

SCHEMA="""
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS leads(id TEXT PRIMARY KEY, name TEXT, email TEXT, phone TEXT, sources TEXT NOT NULL, qualification TEXT NOT NULL, score TEXT, points INTEGER, reason TEXT, confidence REAL, signals TEXT, status TEXT NOT NULL, owner TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS identities(kind TEXT NOT NULL,value TEXT NOT NULL,lead_id TEXT NOT NULL REFERENCES leads(id), PRIMARY KEY(kind,value));
CREATE TABLE IF NOT EXISTS events(source TEXT,event_id TEXT,lead_id TEXT REFERENCES leads(id),result TEXT NOT NULL,PRIMARY KEY(source,event_id));
CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY,lead_id TEXT,event_id TEXT,kind TEXT,detail TEXT,created_at TEXT);
CREATE TABLE IF NOT EXISTS outbox(id TEXT PRIMARY KEY,lead_id TEXT REFERENCES leads(id),kind TEXT,message TEXT,state TEXT,attempts INTEGER DEFAULT 0,created_at TEXT, UNIQUE(lead_id,kind));
CREATE TABLE IF NOT EXISTS errors(id INTEGER PRIMARY KEY,lead_id TEXT,event_id TEXT,kind TEXT,detail TEXT,created_at TEXT);
CREATE TABLE IF NOT EXISTS consultations(lead_id TEXT PRIMARY KEY REFERENCES leads(id),requested_slot TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT);
"""
ALLOWED={'New':{'Qualifying','Opted-out','Handed Over'},'Qualifying':{'Scored','Opted-out','Handed Over'},'Scored':{'Follow-up Sent','Handed Over','Parked','Opted-out','Qualifying','Closed'},'Follow-up Sent':{'Qualifying','Handed Over','Opted-out','Closed','Parked'},'Parked':{'Qualifying','Handed Over','Opted-out'},'Handed Over':{'Opted-out','Handed Over'},'Opted-out':{'Opted-out'},'Closed':{'Opted-out','Handed Over'}}
def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def dump(x):return json.dumps(x,ensure_ascii=False)
def masked(text):
    if text is None:return None
    return re.sub(r'\b(?:\+?\d[\d -]{8,}\d)\b','[PHONE]',re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}','[EMAIL]',str(text)))[:4000]
def audit_input(e):
    text=masked(e.message)
    if e.name:text=re.sub(re.escape(e.name),'[NAME]',text,flags=re.I)
    text=re.sub(r'(?i)\b(company|location):\s*[^;,.\n]+',r'\1: [REDACTED]',text)
    return text
def audit_model(q):
    a=q.model_dump()
    for k in ('email','phone','company','location','evidence','need'):
        a[k]='[redacted]' if a[k] else None
    return a
def transition(db,lid,new):
    old=db.execute('SELECT status FROM leads WHERE id=?',(lid,)).fetchone()[0]
    if new!=old and new not in ALLOWED.get(old,set()):raise ValueError(f'Invalid transition {old} -> {new}')
    db.execute('UPDATE leads SET status=?, updated_at=? WHERE id=?',(new,now(),lid))
def audit(db,lid,event,kind,detail):
    db.execute('INSERT INTO activity(lead_id,event_id,kind,detail,created_at) VALUES(?,?,?,?,?)',(lid,event,kind,dump(detail),now()))
def error(db,lid,event,kind,detail):
    db.execute('INSERT INTO errors(lead_id,event_id,kind,detail,created_at) VALUES(?,?,?,?,?)',(lid,event,kind,dump(detail),now()))
def identities(e):
    values=[]
    for k,v in [('email',email_key(e.email)),('phone',phone_key(e.phone)),(e.source,e.source_identity.strip().lower() if e.source_identity else None)]:
        if v:values.append((k,v))
    return values

def message_for(kind,q):
    if kind=='book':
        url=os.getenv('CONSULTATION_URL','')
        return ('Thank you for your enquiry. Would you prefer a Google Meet consultation? '
                +('You may use our approved scheduling page: '+url if url.startswith('https://') else 'In this simulation, reply with DEMO SLOT A (Tuesday 10:00 IST) or DEMO SLOT B (Thursday 15:00 IST). No real meeting will be scheduled.'))
    if kind=='clarify':
        questions=[]
        if q.budget_inr is None:questions.append('What approximate budget range are you considering?')
        if q.timeline_days is None:questions.append('When would you like the project completed?')
        return 'Thank you for your enquiry. '+' '.join(questions[:2])
    safe_services={'website':'website project','web app':'web application','app':'application','api':'API integration','software':'software project','automation':'automation project','cybersecurity':'cybersecurity project','security audit':'security assessment','ai chatbot':'AI chatbot','crm':'CRM project','dashboard':'dashboard project','web development':'web project'}
    service=safe_services.get((q.need or '').lower(),'technology project')
    return f'Thank you for your interest in a {service}. We would be happy to discuss your requirements when convenient. What would be a good next step for you?'

class CRM:
    def __init__(self,path='leads.sqlite3',delivery=None,qualifier=qualify):
        self.path=str(path);self.delivery=delivery or (lambda message:None);self.qualifier=qualifier
        with self.connect() as db:db.executescript(SCHEMA)
    @contextmanager
    def connect(self):
        # sqlite3.Connection's context manager commits/rolls back but does not close.
        # Explicitly release the file handle even when a transaction raises.
        db=sqlite3.connect(self.path,timeout=4)
        try:
            db.row_factory=sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            with db:
                yield db
        finally:
            db.close()
    def table(self,name):
        if name not in {'leads','events','activity','outbox','errors','consultations'}:raise ValueError('Unknown table')
        with self.connect() as db:return [dict(x) for x in db.execute(f'SELECT * FROM {name}')]
    def process(self,e,variant='v2',mode='offline'):
        # CRM failures retry whole atomic transaction. Repeated event IDs prevent duplicate actions.
        for n in range(3):
            try:return self._process(e,variant,mode)
            except sqlite3.OperationalError as exc:
                if n==2:
                    # This durable local dead-letter is separate from the unavailable CRM.
                    p=Path(self.path+'.deadletter.jsonl')
                    with p.open('a',encoding='utf8') as f:f.write(dump({'event_id':e.event_id,'source':e.source,'error':type(exc).__name__,'timestamp':now(),'note':'Replay original synthetic payload after CRM recovery'})+'\n')
                    raise
                time.sleep(.15*2**n)
    def _process(self,e,variant,mode):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            prev=db.execute('SELECT result FROM events WHERE source=? AND event_id=?',(e.source,e.event_id)).fetchone()
            if prev:return {**json.loads(prev[0]),'replay':True}
            gate=guard(e.message)
            keys=identities(e)
            # Text may contain a contact used to cross-link website/Instagram; never trust a model
            # to fabricate a contact identifier. Only accept literal normalized matches.
            email_in_text=re.search(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}',e.message)
            if email_in_text and email_key(email_in_text.group(0)):keys.append(('email',email_key(email_in_text.group(0))))
            candidates={r[0] for k,v in keys for r in db.execute('SELECT lead_id FROM identities WHERE kind=? AND value=?',(k,v))}
            conflict=len(candidates)>1
            if conflict:gate='identity_conflict'
            lid=next(iter(candidates)) if len(candidates)==1 else uuid.uuid4().hex[:12]
            existing=db.execute('SELECT * FROM leads WHERE id=?',(lid,)).fetchone()
            is_duplicate=existing is not None
            if existing is None:
                db.execute('INSERT INTO leads VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(lid,e.name,email_key(e.email),phone_key(e.phone),dump([e.source]),'{}',None,None,None,None,'{}','New','AI queue',now(),now()))
            else:
                srcs=sorted(set(json.loads(existing['sources'])+[e.source]))
                db.execute('UPDATE leads SET sources=?,email=COALESCE(email,?),phone=COALESCE(phone,?),updated_at=? WHERE id=?',(dump(srcs),email_key(e.email),phone_key(e.phone),now(),lid))
            if not conflict:
                for kind,val in keys:db.execute('INSERT OR IGNORE INTO identities VALUES(?,?,?)',(kind,val,lid))
            audit(db,lid,e.event_id,'input',{'source':e.source,'message_chars':len(e.message),'message_redacted':audit_input(e),'contact_present':bool(keys),'gate':gate})
            if existing and existing['status']=='Opted-out':gate='opt_out'
            if gate=='opt_out':
                # Even opt-out gets a conservative score, but no outbound response.
                q=Qualification(confidence=1,service_fit=False);meta={'model':'policy','prompt':variant,'errors':[],'cost_usd':0,'latency_ms':0,'fallback':False}
            else:
                q,meta=self.qualifier(e,variant,mode)
            if existing and existing['qualification']!='{}' and not gate:
                prior=Qualification.model_validate_json(existing['qualification'])
                merged={k:v for k,v in q.model_dump().items() if v is not None}
                q=prior.model_copy(update=merged)
            if meta['fallback']:error(db,lid,e.event_id,'llm_exhausted',meta['errors'])
            elif meta['errors']:audit(db,lid,e.event_id,'llm_recovered',meta['errors'])
            # Require valid actual contact or same-channel Instagram handle for any automation.
            # Extracted contact can be used only if present in input.
            contact_email=email_key(e.email) or (email_key(email_in_text.group(0)) if email_in_text else None) or (existing['email'] if existing else None)
            contact_phone=phone_key(e.phone) or (existing['phone'] if existing else None)
            q=q.model_copy(update={'email':contact_email,'phone':contact_phone})
            reachable=bool(contact_email or contact_phone or (e.source=='instagram' and e.source_identity))
            r=score(q,reachable)
            action=route(q,r,gate,reachable)
            if existing and existing['status'] in ('Handed Over','Closed') and action!='opt_out':action='human_review'
            if action=='clarify' and db.execute("SELECT 1 FROM outbox WHERE lead_id=? AND kind='clarify'",(lid,)).fetchone():
                action='human_review'  # one round, conservative provisional score retained
            if action in ('book','follow_up','clarify') and db.execute("SELECT COUNT(*) FROM outbox WHERE lead_id=?",(lid,)).fetchone()[0]>=2:
                action='human_review'
            # Explicit demo-only slot acceptance; no fabricated real calendar event or URL.
            if not gate and existing and existing['status'] not in ('Opted-out','Handed Over','Closed') and db.execute("SELECT 1 FROM outbox WHERE lead_id=? AND kind='book' AND state='simulated_sent'",(lid,)).fetchone():
                slot=re.search(r'\bDEMO SLOT ([AB])\b',e.message,re.I)
                if slot and not os.getenv('CONSULTATION_URL'):
                    action='booked_simulated'
                    value={'A':'Tuesday 10:00 IST','B':'Thursday 15:00 IST'}[slot.group(1).upper()]
                    db.execute('INSERT OR IGNORE INTO consultations VALUES(?,?,?,?)',(lid,value,'simulated Google Meet reservation; no actual calendar event',now()))
                elif re.search(r'\b(?:meet|call|consultation|available|slot)\b',e.message,re.I) and not q.need:
                    action='human_review'
                    db.execute('INSERT OR IGNORE INTO consultations VALUES(?,?,?,?)',(lid,'[review requested slot in original input]','awaiting human calendar confirmation',now()))
            db.execute('UPDATE leads SET qualification=?,score=?,points=?,reason=?,confidence=?,signals=?,email=COALESCE(email,?),phone=COALESCE(phone,?),updated_at=? WHERE id=?',(dump(q.model_dump()),r['score'],r['points'],r['reason'],r['confidence'],dump(r['signals']),contact_email,contact_phone,now(),lid))
            audit(db,lid,e.event_id,'qualification',{'model_output_redacted':audit_model(q),'metadata':meta})
            status=db.execute('SELECT status FROM leads WHERE id=?',(lid,)).fetchone()[0]
            if action=='opt_out':
                transition(db,lid,'Opted-out')
                db.execute("UPDATE outbox SET state='cancelled' WHERE lead_id=? AND state IN ('pending','failed')",(lid,))
            elif action=='booked_simulated':
                transition(db,lid,'Closed')
            elif action=='human_review':
                transition(db,lid,'Handed Over')
                db.execute("UPDATE leads SET owner='Human review' WHERE id=?",(lid,))
                db.execute("UPDATE outbox SET state='cancelled' WHERE lead_id=? AND state IN ('pending','failed')",(lid,))
            else:
                transition(db,lid,'Qualifying');transition(db,lid,'Scored')
                if action=='park':transition(db,lid,'Parked')
                else:
                    message=message_for(action,q)
                    db.execute('INSERT OR IGNORE INTO outbox(id,lead_id,kind,message,state,created_at) VALUES(?,?,?,?,?,?)',(uuid.uuid4().hex,lid,action,message,'pending',now()))
                    transition(db,lid,'Follow-up Sent')
            result={'lead_id':lid,'duplicate_contact':is_duplicate,'replay':False,'route':action,**r,'qualification':q.model_dump(),'meta':meta,'gate':gate}
            audit(db,lid,e.event_id,'decision',{'score':r,'route':action,'gate':gate})
            # Log-only sink is idempotent by outbox id, no external API called.
            self._deliver(db,lid,e.event_id)
            result['status']=db.execute('SELECT status FROM leads WHERE id=?',(lid,)).fetchone()[0]
            if result['status']=='Handed Over' and action!='human_review':
                result['intended_route']=action
                result['route']='human_review'
            db.execute('INSERT INTO events VALUES(?,?,?,?)',(e.source,e.event_id,lid,dump(result)))
            return result
    def expire_qualifications(self,hours=48):
        cutoff=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(hours=hours)).isoformat()
        changed=[]
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            for row in db.execute("SELECT * FROM leads WHERE status='Follow-up Sent' AND updated_at<=? AND id IN (SELECT lead_id FROM outbox WHERE kind='clarify' AND state='simulated_sent')",(cutoff,)).fetchall():
                if db.execute("SELECT 1 FROM outbox WHERE lead_id=? AND kind IN ('book','follow_up')",(row['id'],)).fetchone():continue
                transition(db,row['id'],'Handed Over')
                db.execute("UPDATE leads SET owner='Human review' WHERE id=?",(row['id'],))
                audit(db,row['id'],'expiry','decision',{'route':'human_review','reason':'No response within qualification window; conservative score retained'})
                changed.append(row['id'])
        return changed
    def _deliver(self,db,lid,event):
        if db.execute('SELECT status FROM leads WHERE id=?',(lid,)).fetchone()[0] in ('Opted-out','Handed Over'):return
        for row in db.execute("SELECT * FROM outbox WHERE lead_id=? AND state='pending'",(lid,)).fetchall():
            for n in range(3):
                try:
                    self.delivery(row['message'])
                    db.execute("UPDATE outbox SET state='simulated_sent',attempts=attempts+1 WHERE id=?",(row['id'],))
                    audit(db,lid,event,'delivery',{'outbox_id':row['id'],'state':'simulated_sent'});break
                except Exception as exc:
                    db.execute("UPDATE outbox SET attempts=attempts+1 WHERE id=?",(row['id'],))
                    if n==2:
                        db.execute("UPDATE outbox SET state='failed' WHERE id=?",(row['id'],))
                        error(db,lid,event,'delivery_exhausted',type(exc).__name__)
                        transition(db,lid,'Handed Over')
                        db.execute("UPDATE leads SET owner='Human review' WHERE id=?",(lid,))
                    else:time.sleep(.1*2**n)
