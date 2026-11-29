"""Reviewer-demo input adapter. Never registers a verified HBN source."""
import math
import json
from statistics import median

KIND = "browser_task_proxy_v1"
NOTICE = "Experimental demonstration: browser cognitive tasks are uncalibrated proxies, not original HBN/NIH measurements. This output is not a validated prediction or paper performance result."

def composite(events, name):
    rows=[e for e in events if e['task_name']==name]
    if not rows: raise ValueError("Missing task")
    correct=[e for e in rows if e.get('is_correct') is True and e.get('response')==e.get('expected_response')]
    accuracy=len(correct)/len(rows)
    rt=[e['reaction_time_ms'] for e in correct if (name=='card_sort' or e.get('condition')=='incongruent') and type(e.get('reaction_time_ms')) in (int,float) and math.isfinite(e['reaction_time_ms']) and 100<=e['reaction_time_ms']<=10000]
    speed=0.0
    if accuracy>=.8 and len(rt)>=2:
        speed=5*(1-math.log(min(3000,max(500,median(rt)))/500)/math.log(6))
    computed=5*accuracy+speed
    return {'accuracy':accuracy,'median_ms':median(rt) if rt else None,'trials':len(rows),'composite_0_10':computed,'feature_proxy':max(-2.,min(2.,(computed-5)*.4))}

def from_events(events, age):
    from report_jobs import focus_completed_tasks, FOCUS_VERSION, SHORT_FOCUS_VERSION, RESEARCH_FOCUS_VERSION
    # The caller verifies the persisted task version. This helper additionally verifies the full layout.
    if not any(focus_completed_tasks(events,v)==3 for v in (FOCUS_VERSION,SHORT_FOCUS_VERSION,RESEARCH_FOCUS_VERSION)):
        raise ValueError("Incomplete browser assessment")
    record={'schema_version':1,'protocol':'ATTENDX_BROWSER_PROXY','rt_representation':'browser_monotonic_ms','age':float(age)}
    if not math.isfinite(record['age']) or record['age']<=0: raise ValueError('Invalid age')
    for condition, name in [('sustained','sustained_attention'),('impulsive','inhibitory_control')]:
        trials=[]
        for e in events:
            if e['task_name']!='saat' or e['condition']!=name: continue
            outcome={'hit':'hit','omission':'miss','false_alarm':'false alarm','correct_rejection':'correct rejection'}.get(e.get('outcome'))
            if outcome is None: raise ValueError('Invalid SAAT outcome')
            rt=e.get('reaction_time_ms')
            rt=float(rt) if type(rt) in (int,float) and math.isfinite(rt) and 0<rt<=10000 else None
            trials.append({'outcome':outcome,'rt':rt})
        if len(trials) not in (20,40): raise ValueError('Incomplete SAAT condition')
        record[condition]=trials
    metrics={k:composite(events,k) for k in ('flanker','card_sort')}
    record['feature_proxies']={'NIH7_Flanker':metrics['flanker']['feature_proxy'],'NIH7_Card':metrics['card_sort']['feature_proxy']}
    record['score_provenance']={'kind':KIND,'notice':NOTICE,'metrics':metrics,'mapping':'heuristic standardized feature proxy = clip(0.4*(browser composite - 5), -2, 2); no NIH score imputed'}
    return record

def source_from_row(row, age, assets):
    from report_jobs import focus_completed_tasks, FOCUS_VERSION, LIVE_FOCUS_VERSIONS
    if not row or not row['completed_at'] or row['task_version'] not in (FOCUS_VERSION,*LIVE_FOCUS_VERSIONS): return None
    try:
        events=json.loads(row['payload_json'])['events']
        if focus_completed_tasks(events,row['task_version'])!=3: return None
        record=from_events(events,age)
    except (ValueError,TypeError,KeyError,OverflowError): return None
    site=assets['mri'].get('declared_site_acquisition','unknown_demo')
    record['score_provenance']['mri_acquisition']=site
    return {'source_id':'browser-proxy-'+row['session_id'],'assessment_date':row['completed_at'],'site_acquisition':site,'record_json':json.dumps(record,allow_nan=False),'evidence_json':json.dumps({'kind':KIND,'notice':NOTICE}), 'association_json':'{}','pdf_sha256':None,'issued_pdf_sha256':None,'selected':1}
