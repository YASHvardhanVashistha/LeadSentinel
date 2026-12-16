def score(q, reachable):
    signals={
        'service_fit':30 if q.service_fit is True else 0,
        'defined_need':15 if q.need and q.service_fit is True else 0,
        'budget':20 if q.budget_inr is not None and q.budget_inr>=20000 else (10 if q.budget_inr is not None and q.budget_inr>0 else 0),
        'timeline':15 if q.timeline_days is not None and q.timeline_days<=30 else (5 if q.timeline_days is not None and q.timeline_days<=90 else 0),
        'authority':10 if q.decision_maker is True else 0,
        'reachable':10 if reachable else 0,
    }
    points=sum(signals.values())
    # High hot recall: unknown authority is not a hard veto. Out-of-scope is.
    label='Cold' if q.service_fit is False else ('Hot' if points>=80 and q.service_fit is True and q.budget_inr is not None and q.budget_inr>0 and q.timeline_days is not None else ('Warm' if points>=35 else 'Cold'))
    reason=f'{points}/100; '+', '.join(f'{k}={v}' for k,v in signals.items())
    return {'score':label,'points':points,'reason':reason,'signals':signals,'confidence':q.confidence}

def route(q, result, gate, reachable):
    if gate=='opt_out':return 'opt_out'
    if gate:return 'human_review'
    if q.confidence<.60 or not reachable:return 'human_review'
    if q.service_fit is not False and (q.budget_inr is None or q.timeline_days is None):
        return 'clarify'
    return {'Hot':'book','Warm':'follow_up','Cold':'park'}[result['score']]
