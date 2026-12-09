"""Explicit owner research-demo API policy. Chunked recording intake; no scientific jobs."""
import re
ROUTES = [('GET', '/api/auth/assessment-email-preference', 0, 'json', None), ('PUT', '/api/auth/assessment-email-preference', 1024, 'json', None), ('POST', '/api/account/delete', 16384, 'json', None), ('POST', '/api/recording-uploads/[0-9a-f]{32}/chunk-binary/[0-2]/[0-9]{1,9}', 4194304, 'binary', None), ('POST', '/api/multimodal/[A-Za-z0-9_-]{1,80}/cognitive-pdf-import', 2800000, 'json', None), ('GET', '/api/onboarding', 0, 'json', None), ('POST', '/api/workspace-analyses', 16384, 'json', None), ('GET', '/api/participants', 0, 'json', None), ('POST', '/api/participants', 16384, 'json', None), ('GET', '/api/assessment-sessions', 0, 'json', None), ('POST', '/api/assessment-sessions', 16384, 'json', None), ('GET', '/api/assessment-sessions/[A-Za-z0-9_-]{1,80}', 0, 'json', 'attempt'), ('POST', '/api/assessment-sessions/[A-Za-z0-9_-]{1,80}/consent', 16384, 'json', None), ('GET', '/api/assessment-sessions/[A-Za-z0-9_-]{1,80}/readiness', 0, 'json', None), ('GET', '/api/assessment-sessions/[A-Za-z0-9_-]{1,80}/cognitive-pdf', 0, 'pdf', 'cognitivePdf'), ('POST', '/api/assessment-sessions/[A-Za-z0-9_-]{1,80}/cognitive-email/retry', 0, 'json', None), ('GET', '/api/multimodal/[A-Za-z0-9_-]{1,80}', 0, 'json', None), ('PUT', '/api/multimodal/[A-Za-z0-9_-]{1,80}/details', 16384, 'json', None), ('PUT', '/api/multimodal/[A-Za-z0-9_-]{1,80}/delivery', 16384, 'json', None), ('POST', '/api/multimodal/[A-Za-z0-9_-]{1,80}/abandon', 0, 'json', None), ('GET', '/api/behavioral-sessions', 0, 'json', 'assessment_session_id'), ('POST', '/api/behavioral-sessions', 2100000, 'json', None), ('GET', '/api/focus-checkpoints', 0, 'json', None), ('POST', '/api/focus-checkpoints', 16384, 'json', None), ('POST', '/api/focus-checkpoints/[A-Za-z0-9_-]{1,80}/claim', 16384, 'json', None), ('PUT', '/api/focus-checkpoints/[A-Za-z0-9_-]{1,80}', 2100000, 'json', None), ('DELETE', '/api/focus-checkpoints/[A-Za-z0-9_-]{1,80}', 0, 'json', 'revision'), ('PATCH', '/api/onboarding/profile', 16384, 'json', None), ('GET', '/api/reports', 0, 'json', None), ('GET', '/api/reports/[A-Za-z0-9_-]{1,80}', 0, 'json', None), ('GET', '/api/reports/[A-Za-z0-9_-]{1,80}/pdf', 0, 'pdf', 'reportPdf'), ('GET', '/api/reports/[A-Za-z0-9_-]{1,80}/cognitive-pdf', 0, 'pdf', 'reportPdf'), ('POST', '/api/recording-uploads/start', 16384, 'json', None), ('POST', '/api/recording-uploads/[0-9a-f]{32}/chunk', 4200000, 'json', None), ('POST', '/api/recording-uploads/[0-9a-f]{32}/finish', 0, 'json', None), ('GET', '/api/recording-uploads/[0-9a-f]{32}/status', 0, 'json', None), ('POST', '/api/recording-uploads/[0-9a-f]{32}/cancel', 0, 'json', None), ('POST', '/api/analysis-sessions/[A-Za-z0-9_-]{1,80}', 0, 'json', 'expected_source'), ('GET', '/api/analysis-jobs/[A-Za-z0-9_-]{1,80}', 0, 'json', None), ('GET', '/api/assessment-sessions/[A-Za-z0-9_-]{1,80}/recordings/[A-Za-z0-9_-]{1,80}/preview', 0, 'json', None), ('GET', '/api/reports/[A-Za-z0-9_-]{1,80}/visuals', 0, 'json', 'visuals'), ('POST', '/api/multimodal/[A-Za-z0-9_-]{1,80}/cognitive-history/[A-Za-z0-9_-]{1,80}', 0, 'json', None), ('GET', '/api/multimodal/[A-Za-z0-9_-]{1,80}/cognitive-history/[A-Za-z0-9_-]{1,80}/pdf', 0, 'pdf', None), ('POST', '/api/multimodal/[A-Za-z0-9_-]{1,80}/retry-email', 0, 'json', None)]
BLOCKED = [('POST', '/api/uploads/(eeg|mri)'), ('POST', '/api/preview-sessions/[A-Za-z0-9_-]{1,80}'), ('POST', '/api/multimodal/[A-Za-z0-9_-]{1,80}/cognitive-report')]
def match_route(method,path,query):
    for verb,pattern,limit,kind,param in ROUTES:
        if method==verb and re.fullmatch(pattern,path):
            pairs=list(query.multi_items())
            if param in {'attempt', 'cognitivePdf', 'reportPdf'}:
                patterns = ({'attempt': r'[A-Za-z0-9_-]{1,65}'} if param == 'attempt'
                            else {'preview': 'true'})
                if param == 'cognitivePdf':
                    patterns['attempt'] = r'[A-Za-z0-9_-]{1,65}'
                if len({k for k, v in pairs}) != len(pairs):
                    return None
                return (limit, kind) if all(k in patterns and re.fullmatch(patterns[k], v) for k, v in pairs) else None
            if param=='visuals':
                patterns={'kind': 'eeg|spectrum|mri-summary|mri', 'condition': 'EC|EO', 'electrode': '[A-Za-z0-9_-]{1,20}', 'mode': 'original|gray|tissue', 'plane': 'axial|coronal|sagittal', 'index': '[0-9]{1,4}', 'tissue': '[0-3]'}
                if len(pairs)>len(patterns) or len({k for k,v in pairs})!=len(pairs) or not any(k=='kind' for k,v in pairs): return None
                return (limit,kind) if all(k in patterns and re.fullmatch(patterns[k],v) for k,v in pairs) else None
            if not pairs:
                if param=='revision': return None
                return (limit,kind)
            if len(pairs)!=1 or pairs[0][0]!=param: return None
            val=pairs[0][1]
            if param=='revision' and re.fullmatch(r'[0-9]{1,10}',val): return (limit,kind)
            if param in {'assessment_session_id','expected_source'} and re.fullmatch(r'[A-Za-z0-9_-]{1,80}',val): return (limit,kind)
            return None
    return None

def blocked_route(method,path):
    return any(method==verb and re.fullmatch(pattern,path) for verb,pattern in BLOCKED)
