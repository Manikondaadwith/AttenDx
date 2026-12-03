# Path/bootstrap adaptation of the verified historical TRAINING_SOURCE.py.
# Original scientific transforms, fitting, evaluation and checks are unchanged.
from pathlib import Path
from training_path_config import parse_config, read_qc_exclusions

if "RESEARCH_SETTINGS" not in globals():
    if __name__ != "__main__":
        raise RuntimeError("Run this source as a script; do not import it.")
    RESEARCH_BASE_SOURCE = Path(__file__).resolve()
    RESEARCH_SETTINGS = parse_config(RESEARCH_BASE_SOURCE.parents[2])

# HBN advanced behavioral-only study. Strict 310/80. No diagnostic or imaging predictors.
# Historical 80-person test is reused and exploratory. Never choose recipes on test.
import os
for var in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[var]='1'
from pathlib import Path
from datetime import datetime, timezone
import re, time, json, hashlib, zipfile, warnings, platform
import numpy as np
import pandas as pd
import sklearn, scipy, joblib
from scipy.special import ndtri, expit
from sklearn.model_selection import StratifiedKFold
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler, PolynomialFeatures
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from sklearn.svm import SVC
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
from sklearn.metrics import (roc_auc_score, balanced_accuracy_score, accuracy_score,
    confusion_matrix, f1_score, matthews_corrcoef, average_precision_score, precision_score)
from sklearn.utils.class_weight import compute_sample_weight
from threadpoolctl import threadpool_limits
threadpool_limits(1)
SEED = 20261120
ROOT = RESEARCH_SETTINGS["input_root"]
OUT = RESEARCH_SETTINGS["output_root"] / ('HBN_FUSION_STRICT310_FINAL_' + datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S'))
OUT.mkdir(mode=0o700, parents=False, exist_ok=False)
START = time.monotonic()
# The frozen development roster hashes verify that the same exclusions were applied.
ID_RE = re.compile(r'NDAR[A-Z0-9]{8}(?![A-Z0-9])',re.I)
def pid(x):
    v={m.group(0).upper() for m in ID_RE.finditer(str(x))}
    return next(iter(v)) if len(v)==1 else None
def sha_file(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda:f.read(1<<20),b''): h.update(b)
    return h.hexdigest()
def truthful(s):
    return s.astype(str).str.strip().str.lower().isin(['true','1','1.0','yes'])

QC13 = read_qc_exclusions(RESEARCH_SETTINGS["qc_exclusions_csv"], pid)
eeg_path = RESEARCH_SETTINGS["eeg_features_csv"]
split_path = RESEARCH_SETTINGS["frozen_split_csv"]
print('EEG cohort roster:',eeg_path,'sha256',sha_file(eeg_path))
print('Frozen split:',split_path,'sha256',sha_file(split_path))
# Prevent accidental alternative versions of the historical EEG cohort.
assert sha_file(eeg_path)=='3d92357843cb578df12a509eab418939c9c1bd49cdbdbc907c0ed9ce0f249a83', 'Unexpected original EEG V8 version'
assert sha_file(split_path)=='908d084eee672c3ec6171c324015e22f6534ae6aaca2c4b18d476f3d2d79eec2'
sp=pd.read_csv(split_path,dtype={'participant_id':str})
sp['participant_id']=sp.participant_id.map(pid)
assert sp.participant_id.notna().all() and sp.participant_id.is_unique and len(sp)==544
assert sp.partition.value_counts().to_dict()=={'DEVELOPMENT':435,'LOCKED_TEST_DO_NOT_USE':109}
lock=set(sp.loc[sp.partition.eq('LOCKED_TEST_DO_NOT_USE'),'participant_id'])
assert hashlib.sha256('\n'.join(sorted(lock)).encode()).hexdigest()=='988ebe210554e1645872f626487fab17a1b271f2929d6301f3cd14a8220215f2'
e=pd.read_csv(eeg_path,usecols=['participant_id','target','diagnosis','processing_version','format','cohort_block','EC_condition_usable'],low_memory=False,dtype={'participant_id':str})
e['participant_id']=e.participant_id.map(pid)
assert e.participant_id.is_unique and e.participant_id.notna().all()
assert {'cohort_block','format','EC_condition_usable','target','diagnosis','processing_version'} <= set(e.columns)
e=e.loc[e.cohort_block.eq('01_KAGGLE_OLD_COHORT') &
        e['format'].astype(str).str.upper().eq('SET') &
        truthful(e.EC_condition_usable) &
        e.processing_version.astype(str).str.contains('HBN_EEG_PYTHON_V8_0',regex=False),
        ['participant_id','target','diagnosis']].copy()
e['target']=pd.to_numeric(e.target,errors='raise').astype(int)
assert e.target.isin([0,1]).all() and e.diagnosis.astype(str).str.upper().str.strip().map({'ADHD':1,'NODX':0}).eq(e.target).all()
cohort=e.merge(sp[['participant_id','partition']],on='participant_id',how='inner',validate='one_to_one')
assert len(cohort)==403 and cohort.groupby(['partition','target']).size().to_dict()=={
    ('DEVELOPMENT',0):44,('DEVELOPMENT',1):279,
    ('LOCKED_TEST_DO_NOT_USE',0):11,('LOCKED_TEST_DO_NOT_USE',1):69}
# These 13 were removed from EEG train. Enforce the SAME EXCLUSION in
# the MRI population BEFORE fitting, CV scoring, loading MRI or metadata.
ORIGINAL_DEV=set(cohort.loc[cohort.partition.eq('DEVELOPMENT'),'participant_id'])
assert QC13 <= ORIGINAL_DEV
assert cohort.set_index('participant_id').loc[sorted(QC13),'target'].eq(1).all()
cohort=cohort.loc[~cohort.participant_id.isin(QC13)].copy()
D=cohort.loc[cohort.partition.eq('DEVELOPMENT')].sort_values('participant_id').reset_index(drop=True)
T=cohort.loc[cohort.partition.eq('LOCKED_TEST_DO_NOT_USE')].sort_values('participant_id').reset_index(drop=True)
assert len(D)==310 and len(T)==80 and len(cohort)==390
assert D.target.value_counts().to_dict()=={1:266,0:44}
assert T.target.value_counts().to_dict()=={1:69,0:11}
assert not set(D.participant_id)&set(T.participant_id)
assert QC13.isdisjoint(set(cohort.participant_id))
(OUT/'EXCLUDED_EEG_QC13_ONLY_AUDIT.csv').write_text('participant_id,origin,not_in_behavior_train_or_validation\n'+''.join(
 f'{p},EEG_CHANNEL_COVERAGE_QC,True\n' for p in sorted(QC13)))
(OUT/'STRICT_DEVELOPMENT_310_ROSTER.csv').write_text(D[['participant_id','target']].to_csv(index=False))
(OUT/'STRICT_TEST_80_ROSTER.csv').write_text(T[['participant_id','target']].to_csv(index=False))
print('STRICT BEHAVIOR population: development',len(D),'ADHD=266 NoDX=44; retrospective test',len(T),'ADHD=69 NoDX=11')
print('PASS: all 13 EEG-QC exclusions absent from the behavior train AND development evaluation roster.')
assert hashlib.sha256(D[['participant_id','target']].to_csv(index=False).encode()).hexdigest()=='7c02035e70b3a277a635940e0cfa9786bddfd70e9b68d031370c99d691fe6255'
assert hashlib.sha256(T[['participant_id','target']].to_csv(index=False).encode()).hexdigest()=='177ff5eed55de1f4ce4705d33e052f2a2fa8c3d79e17eb815c7e357ea34a9ba9'
print('STRICT DEV 310 roster SHA256 (sorted ID+target):',hashlib.sha256(D[['participant_id','target']].to_csv(index=False).encode()).hexdigest())
print('STRICT TEST 80 roster SHA256 (sorted ID+target):',hashlib.sha256(T[['participant_id','target']].to_csv(index=False).encode()).hexdigest())

fold_files=[RESEARCH_SETTINGS["historical_outer_folds_csv"]]
fold_files=list(dict.fromkeys(fold_files))
if fold_files:
    folded=[]
    for p in fold_files:
        f=pd.read_csv(p)
        if not {'participant_id','repeat','outer_fold','target'} <= set(f.columns): continue
        f['participant_id']=f.participant_id.map(pid)
        if len(f)==646 and set(f.participant_id)==ORIGINAL_DEV:
            folded.append((p,f.loc[~f.participant_id.isin(QC13)].copy()))
    assert folded, 'Found fold files but none match the historical 323-person cohort'
    if len(folded)>1:
        signatures={hashlib.sha256(f.sort_values(['repeat','participant_id']).to_csv(index=False).encode()).hexdigest() for _,f in folded}
        assert len(signatures)==1,'Conflicting historical fold manifests; stop.'
    fold_path,fold_df=folded[0]
    fold_source='RECOVERED_FROZEN_FUSION_FOLDS'
    print('Recovered historical folds:',fold_path)
else:
    raise FileNotFoundError('Attach FUSION_OUTER_FOLDS.csv from recovered V6 dataset.')
fold_df['participant_id']=fold_df.participant_id.map(pid)
assert len(fold_df)==620
for rep,g in fold_df.groupby('repeat'):
    assert set(g.participant_id)==set(D.participant_id) and g.participant_id.is_unique
    assert set(g.outer_fold)=={1,2,3}
    assert np.array_equal(g.set_index('participant_id').loc[D.participant_id,'target'].to_numpy(int),D.target.to_numpy(int))
fold_df.to_csv(OUT/'FOLDS_USED.csv',index=False)
assert sha_file(OUT/'FOLDS_USED.csv')=='3a7effe25570cb2117a60178c5b0d371d279bc89a7301c18a53b1b8fd908bf12', 'Strict historical fold file changed; compare manifests.'
FOLDS=[]
for repeat,g in fold_df.groupby('repeat'):
    for fold,v in g.groupby('outer_fold'):
        valid=np.flatnonzero(D.participant_id.isin(v.participant_id))
        train=np.flatnonzero(~D.participant_id.isin(v.participant_id))
        assert len(valid)>=90 and len(valid)<=108 and set(D.target.iloc[valid])=={0,1}
        FOLDS.append((int(repeat),int(fold),train,valid))
assert len(FOLDS)==6
assert fold_source=="RECOVERED_FROZEN_FUSION_FOLDS", "Attach recovered historical fold manifest before training."

SAAT = RESEARCH_SETTINGS["saat_csv"]
NIH = RESEARCH_SETTINGS["nih_scores_csv"]
AGE = RESEARCH_SETTINGS["age_metadata_tsv"]
print('SAAT:',SAAT,'NIH:',NIH,'age adjustment only:',AGE,flush=True)
fields=['accuracy','omission_rate','commission_rate','dprime','criterion']
contrast=fields[:4]
rtfields=['logrt_median','logrt_iqr','logrt_mad','logrt_p90_minus_median','rt_cv']
rtcontrast=['logrt_median','logrt_iqr','rt_cv']
OUTCOME=[f'{c}_{f}' for c in ('sustained','impulsive') for f in fields]+[f'contrast_{f}' for f in contrast]
RT=[f'{c}_{f}' for c in ('sustained','impulsive') for f in rtfields]+[f'contrast_{f}' for f in rtcontrast]
header=pd.read_csv(SAAT,nrows=0,encoding='utf-8-sig').columns
original={c.strip():c for c in header}
assert len(original)==len(header) and 'EID' in original
schema={}
for cond in ('Sustained','Impulsive'):
    fam={}
    for family in ('trial_accuracy','response_window','correct_button','response_time'):
        cols=[c for c in original if cond.lower() in c.lower() and family in c.lower()]
        assert len(cols)==40,(cond,family,len(cols))
        slots={}
        for c in cols:
            m=re.search(r'trial[\s_-]*(\d+)',c,re.I)
            nums=[m.group(1)] if m else re.findall(r'\d+',c)
            assert len(nums)==1 and int(nums[0]) not in slots,('ambiguous trial',c)
            slots[int(nums[0])]=c
        fam[family]=slots
    assert all(set(v)==set(fam['trial_accuracy']) for v in fam.values())
    schema[cond]=fam
assert len(OUTCOME)==14 and len(RT)==13
nih_header=pd.read_csv(NIH,nrows=0,encoding='utf-8-sig').columns
nih_orig={c.strip():c for c in nih_header}
assert len(nih_orig)==len(nih_header) and 'EID' in nih_orig
NIH2=['NIH7_Flanker','NIH7_Card']
assert set(NIH2)<=set(nih_orig),('NIH baseline missing',list(nih_header))
# Only explicit task names and score/percentile suffixes; no diagnosis, symptom, site,
# completion, age, or questionnaire fields. Do not silently guess ambiguous columns.
NIH_EXTRA=[c for c in nih_orig if c not in NIH2 and re.fullmatch(r'NIH7_(?:Flanker|Card|List|Pattern)(?:_(?:score|percentile|percent|pct|perc))?',c,re.I)]
NIH_ALL=NIH2+sorted(NIH_EXTRA)
print('NIH allowed columns:',NIH_ALL)

def subset_csv(path,cols,id_col,ids,sep=','):
    parts=[]
    for ch in pd.read_csv(path,usecols=cols,sep=sep,chunksize=128,low_memory=False,encoding='utf-8-sig'):
        ch['participant_id']=ch[id_col].map(pid)
        parts.append(ch.loc[ch.participant_id.isin(ids)].copy())
    return pd.concat(parts,ignore_index=True)


def fit_baseline(data,recipe):
    cols=blocks[recipe['block']]; y=data.target.to_numpy(int)
    imp=SimpleImputer(strategy='median',keep_empty_features=True)
    x=imp.fit_transform(data[cols].to_numpy(float)); nuisance=None
    if recipe['adjust']:
        nuisance=make_pipeline(PolynomialFeatures(2,include_bias=False),StandardScaler(),Ridge(alpha=10.))
        a=data[['age']].to_numpy(float);nuisance.fit(a,x);x=x-nuisance.predict(a)
    sc=StandardScaler();x=sc.fit_transform(x);poly=None;sc2=None
    if recipe['model']=='POLY_LR':
        poly=PolynomialFeatures(2,include_bias=False);x=poly.fit_transform(x);sc2=StandardScaler();x=sc2.fit_transform(x)
    k=recipe['model'];c=recipe.get('C',.1)
    if k in ('LR','POLY_LR'): model=LogisticRegression(C=c,class_weight='balanced',solver='liblinear',max_iter=2000,random_state=SEED)
    elif k=='ELASTIC':model=LogisticRegression(C=c,class_weight='balanced',solver='saga',penalty='elasticnet',l1_ratio=.5,max_iter=2500,tol=.001,random_state=SEED)
    elif k=='LDA':model=LinearDiscriminantAnalysis(solver='lsqr',shrinkage='auto',priors=[.5,.5])
    elif k=='SVM':model=SVC(C=c,kernel='rbf',gamma='scale',class_weight='balanced',probability=True,random_state=SEED)
    elif k=='HGB':model=HistGradientBoostingClassifier(max_iter=60,learning_rate=.05,max_leaf_nodes=3,min_samples_leaf=20,l2_regularization=10,early_stopping=False,random_state=SEED)
    elif k=='ET':model=ExtraTreesClassifier(n_estimators=120,max_depth=4,min_samples_leaf=8,max_features=.7,class_weight='balanced',n_jobs=1,random_state=SEED)
    else:raise ValueError(k)
    if k=='HGB':model.fit(x,y,sample_weight=compute_sample_weight('balanced',y))
    else:model.fit(x,y)
    return dict(columns=cols,recipe=recipe,imputer=imp,nuisance=nuisance,scaler=sc,poly=poly,scaler2=sc2,model=model,training_ids=data.participant_id.tolist())

def predict_baseline(obj,data):
    x=obj['imputer'].transform(data[obj['columns']].to_numpy(float))
    if obj['nuisance'] is not None:x=x-obj['nuisance'].predict(data[['age']].to_numpy(float))
    x=obj['scaler'].transform(x)
    if obj['poly'] is not None:x=obj['scaler2'].transform(obj['poly'].transform(x))
    p=obj['model'].predict_proba(x)[:,list(obj['model'].classes_).index(1)]
    assert np.isfinite(p).all() and ((p>=0)&(p<=1)).all()
    return p



def met(y,p,threshold=.5):
    pred=(p>=threshold).astype(int);tn,fp,fn,tp=confusion_matrix(y,pred,labels=[0,1]).ravel()
    return dict(AUC=roc_auc_score(y,p),BA=balanced_accuracy_score(y,pred),ACC=accuracy_score(y,pred),SENS=tp/(tp+fn),SPEC=tn/(tn+fp),F1=f1_score(y,pred,zero_division=0),MACRO_F1=f1_score(y,pred,average='macro',zero_division=0),MCC=matthews_corrcoef(y,pred),PR_AUC=average_precision_score(y,p),TN=int(tn),FP=int(fp),FN=int(fn),TP=int(tp))

def threshold_from(y,p):
    # Training OOF only, conservative tie-break towards .5; never tune on outer/test labels.
    cand=np.unique(np.r_[.5,np.quantile(p,np.linspace(.1,.9,33))]);
    return float(max(cand,key=lambda t:(balanced_accuracy_score(y,p>=t),-abs(t-.5))))



# V3: explicit source audit, small fixed grid, training expansion, psychometrics, nested experts.
# Final retrospective comparison: historical test repeatedly examined; no test-driven model selection.
EVALUATE_RETROSPECTIVE_TEST = True
TRY_TABPFN_INSTALL = False  # set True only with Kaggle internet and accepted applicable model terms
# Optional external reference cohort: authorized CSV of participant_id,target,diagnosis;
# set a path only after label eligibility and independence are documented.
AUTHORIZED_EXTERNAL_ROSTER = None
EXTERNAL_LABEL_EVIDENCE = ''
# Set only from the exact release dictionary. No guessed units or score semantics.
VERIFIED_RT_UNITS = None  # 'ms' or 's' only with documentation
VERIFIED_RT_EVIDENCE = ''
VERIFIED_NIH_AGE_STANDARDIZED = []  # raw NIH preserved regardless, no double-adjustment by default
VERIFIED_EXTRA_COLUMNS = {}  # optional exact filename -> explicit objective performance columns from dictionary
from sklearn.preprocessing import SplineTransformer
from sklearn.covariance import LedoitWolf
from scipy.special import logit
from scipy.linalg import solve_triangular
from scipy.stats import spearmanr
import torch
from torch import nn
import importlib.util, subprocess, sys
DEVICE=torch.device('cuda' if torch.cuda.is_available() else 'cpu')
torch.set_num_threads(1)
try:
    from catboost import CatBoostClassifier
except ImportError:
    CatBoostClassifier=None
assert VERIFIED_RT_UNITS in (None,'ms','s')
assert VERIFIED_RT_UNITS is None or VERIFIED_RT_EVIDENCE.strip()
# Archive inventory: no automatic assertion that a dictionary filename establishes semantics.
dict_paths=[p for p in ROOT.rglob('*') if p.is_file() and re.search(r'data.?dict|dictionary',p.name,re.I)]
dict_rows=[]
for p in dict_paths:
    row={'path':str(p),'sha256':sha_file(p),'relevant_members':''}
    if zipfile.is_zipfile(p):
        with zipfile.ZipFile(p) as z:
            row['relevant_members']=';'.join(n for n in z.namelist() if re.search(r'SAAT|NIH|WISC|Flanker|Boxed|BRT',n,re.I))
    dict_rows.append(row)
pd.DataFrame(dict_rows,columns=['path','sha256','relevant_members']).to_csv(OUT/'DICTIONARY_INVENTORY.csv',index=False)
# Optional explicit release dictionary rows for manual review. Do not infer units from ranges.
(OUT/'SCORING_EVIDENCE.json').write_text(json.dumps(dict(
 outcome_labels='literal hit/miss/false alarm/correct rejection; no condition remapping',
 protocol='https://fcon_1000.projects.nitrc.org/indi/cmi_healthy_brain_network_working/assessments/ace.html',
 original_ACE_comparison='https://pmc.ncbi.nlm.nih.gov/articles/PMC11745064/',
 release_dictionary='https://fcon_1000.projects.nitrc.org/indi/cmi_healthy_brain_network/File/_pheno/Release11_DataDict_Apr2024.zip',
 rt_units=VERIFIED_RT_UNITS,rt_evidence=VERIFIED_RT_EVIDENCE,nih_verified=VERIFIED_NIH_AGE_STANDARDIZED,
 restrictions='no adaptive-window, chronological, absolute RT-cutoff or inferred NIH re-norming; log RT in source units, training-fold clipping',
 status='partial source verification; dictionary semantics require manual confirmation'),indent=2))
# Extend ONLY frozen development, using the same pre-existing binary cohort manifest labels.
extra_ids=set(sp.loc[sp.partition.eq('DEVELOPMENT'),'participant_id'])-set(D.participant_id)-QC13
assert len(extra_ids)==112 and not extra_ids&lock
manifest_paths=list(ROOT.rglob('analysis_cohort_592.csv'))
E=pd.DataFrame(columns=['participant_id','target'])
if len(manifest_paths)==1:
    m=pd.read_csv(manifest_paths[0],low_memory=False)
    if {'participant_id','target'}<=set(m):
        m['participant_id']=m.participant_id.map(pid);m=m[m.participant_id.isin(set(D.participant_id)|extra_ids)].copy()
        m['target']=pd.to_numeric(m.target,errors='coerce')
        assert m.participant_id.is_unique,'Conflicting cohort manifest IDs'
        ref=D[['participant_id','target']].merge(m[['participant_id','target']],on='participant_id',suffixes=('','_manifest'),validate='one_to_one')
        assert len(ref)==310 and ref.target.eq(ref.target_manifest).all(),'Manifest labels differ from frozen cohort'
        # Existing manifest is authoritative for previous V6 cohort; if diagnosis available, verify exact binary semantics.
        m=m[m.target.isin([0,1])]
        if 'diagnosis' in m:
            m=m[m.diagnosis.astype(str).str.strip().str.upper().map({'ADHD':1,'NODX':0}).eq(m.target)]
        E=m.loc[m.participant_id.isin(extra_ids),['participant_id','target']].copy();E.target=E.target.astype(int)
        print('Expansion label source:',manifest_paths[0],sha_file(manifest_paths[0]))
# If manifest unavailable, do not infer labels from missing diagnosis or questionnaire values.
assert set(E.participant_id)<=extra_ids
external=pd.DataFrame(columns=['participant_id','target'])
if AUTHORIZED_EXTERNAL_ROSTER:
    assert EXTERNAL_LABEL_EVIDENCE.strip(), 'Document external eligibility before using it'
    ex_path=Path(AUTHORIZED_EXTERNAL_ROSTER);assert ex_path.is_file()
    external=pd.read_csv(ex_path,usecols=['participant_id','target','diagnosis']);external.participant_id=external.participant_id.map(pid);external.target=pd.to_numeric(external.target,errors='coerce')
    assert external.participant_id.notna().all() and external.participant_id.is_unique
    assert external.diagnosis.astype(str).str.strip().str.upper().map({'ADHD':1,'NODX':0}).eq(external.target).all()
    assert not set(external.participant_id)&(set(sp.participant_id)|QC13), 'External cohort overlaps original 544 or QC13'
    external=external[['participant_id','target']].copy();external.target=external.target.astype(int)
print('Expansion label candidates',len(E),'out of',len(extra_ids),flush=True)
# Additional tasks: recognize exact objective task files and constrained performance-summary columns.
TASK_RE=re.compile(r'^(?:ace[_-]?(?:brt|basic[_-]?response[_-]?time|flanker|boxed|forward[_-]?spatial[_-]?span|backward[s]?[_-]?spatial[_-]?span)|wisc(?:[_-]?v)?(?:[_-]?scores)?(?:[_-]?r11)?)$',re.I)
TASK_COL_RE=re.compile(r'(?:(?:brt|flanker|boxed|congruent|incongruent|forward|backward|overall|dominant|nondominant)[ _.-]+)*(?:accuracy|(?:mean|median)[ _.-]?(?:rt|reaction[ _.-]?time|response[ _.-]?time)(?:[ _.-]?correct)?|rt[ _.-]?(?:mean|median|sd|std|cv)(?:[ _.-]?correct)?|(?:max|maximum)[ _.-]?(?:span|level)|span[ _.-]?score|rate[ _.-]?correct[ _.-]?score|dprime|d[ _.-]?prime|commission[ _.-]?rate|omission[ _.-]?rate)',re.I)
WISC_COL_RE=re.compile(r'(?:WISC(?:_V)?[_ -]?)?(?:WMI|PSI|Working[_ -]?Memory[_ -]?Index|Processing[_ -]?Speed[_ -]?Index)(?:[_ -]?(?:standard[_ -]?score|composite[_ -]?score|score))?',re.I)
TASK_SPECS=[];inventory=[];paths={}
for p in ROOT.rglob('*.csv'):
    if TASK_RE.fullmatch(p.stem) or p.name in VERIFIED_EXTRA_COLUMNS:paths.setdefault(p.name.lower(),[]).append(p)
for name,pp in sorted(paths.items()):
    if len(pp)!=1:
        inventory.append(dict(path=';'.join(map(str,pp)),status='DUPLICATE_FILE_REVIEW',columns=''));continue
    p=pp[0];h=list(pd.read_csv(p,nrows=0,encoding='utf-8-sig').columns);ids=[c for c in h if c.strip() in ('EID','participant_id')]
    allow=VERIFIED_EXTRA_COLUMNS.get(p.name,None)
    cols=[c for c in h if (c in allow if allow is not None else (WISC_COL_RE.fullmatch(c.strip()) if p.stem.lower().startswith('wisc') else TASK_COL_RE.fullmatch(c.strip())))]
    # Hard guard even for manually provided columns.
    cols=[c for c in cols if not re.search(r'diagnos|adhd|symptom|medicat|site|age|sex|visit|date|id$|completed',c,re.I)]
    status='CANDIDATE_PERFORMANCE' if len(ids)==1 and cols else 'REVIEW_SCHEMA'
    inventory.append(dict(path=str(p),status=status,columns=json.dumps(cols),headers=json.dumps(h)))
    if status=='CANDIDATE_PERFORMANCE':TASK_SPECS.append(dict(path=p,id=ids[0],cols=cols,task=p.stem.lower()))
pd.DataFrame(inventory,columns=['path','status','columns','headers']).to_csv(OUT/'ADDITIONAL_TASK_INVENTORY.csv',index=False)
print('Additional candidate tasks:',[(x['task'],x['cols']) for x in TASK_SPECS],flush=True)
# Load raw response measurements for requested IDs only; tolerate missing EXTRA participants, never remove strict participants.
def raw_extract(roster,strict_ids):
    ids=set(roster.participant_id);req=['EID']+[c for fam in schema.values() for slots in fam.values() for c in slots.values()]
    rr=subset_csv(SAAT,[original[c] for c in req],original['EID'],ids);rr.columns=rr.columns.str.strip()
    dup=set(rr.loc[rr.participant_id.duplicated(False),'participant_id']);assert not dup&strict_ids,'Strict SAAT duplicate IDs'
    rr=rr[~rr.participant_id.isin(dup)]
    rows=[];audit=[];trials={}
    for _,row in rr.iterrows():
        rec={'participant_id':row.participant_id}; ar={'participant_id':row.participant_id}; arr=[];valid=True
        for cond,fam in schema.items():
            pre=cond.lower();slots=sorted(fam['trial_accuracy'])
            v=np.array([re.sub(r'[\s_-]+',' ',str(row[fam['trial_accuracy'][i]]).strip().lower()) for i in slots]);valid &= set(v)<={'hit','miss','false alarm','correct rejection'}
            def num(f):return pd.to_numeric(pd.Series([row[fam[f][i]] for i in slots]),errors='coerce').to_numpy(float)
            rt=num('response_time');b=num('correct_button');win=num('response_window')
            h,m,fa,cr=[int((v==x).sum()) for x in ('hit','miss','false alarm','correct rejection')];t=h+m;u=fa+cr
            valid &= bool(t>0 and u>0)
            target=np.isin(v,['hit','miss']);ar.update({f'{pre}_hits':h,f'{pre}_misses':m,f'{pre}_fa':fa,f'{pre}_cr':cr,f'{pre}_button1_target_agreement':float(np.mean((b==1)==target)),f'{pre}_button0_target_agreement':float(np.mean((b==0)==target)),f'{pre}_button_invalid':int((~np.isin(b,[0,1])).sum()),f'{pre}_window_min':float(np.nanmin(win)) if np.isfinite(win).any() else np.nan,f'{pre}_window_max':float(np.nanmax(win)) if np.isfinite(win).any() else np.nan})
            if not t or not u:continue
            zh=ndtri((h+.5)/(t+1));zf=ndtri((fa+.5)/(u+1));rec.update({f'{pre}_{f}':a for f,a in zip(fields,[(h+cr)/40,m/t,fa/u,zh-zf,-.5*(zh+zf)])})
            good=(v=='hit')&np.isfinite(rt)&(rt>0);z=np.full(40,np.nan);z[good]=np.log(rt[good]);ar[f'{pre}_valid_rt']=int(good.sum());ar[f'{pre}_rt_min']=float(np.min(rt[good])) if good.any() else np.nan;ar[f'{pre}_rt_max']=float(np.max(rt[good])) if good.any() else np.nan
            if VERIFIED_RT_UNITS:
                sec=rt/(1000 if VERIFIED_RT_UNITS=='ms' else 1);z[(sec<.1)|(sec>5)]=np.nan
            rec.update({f'{pre}_h':h,f'{pre}_m':m,f'{pre}_fa':fa,f'{pre}_cr':cr})
            arr.append(z)
        if valid and len(arr)==2:
            for f in contrast:rec['contrast_'+f]=rec['impulsive_'+f]-rec['sustained_'+f]
            rows.append(rec);trials[row.participant_id]=np.stack(arr)
        ar['valid_outcomes']=bool(valid);audit.append(ar)
    a=pd.DataFrame(audit)
    if not strict_ids<=set(trials):
        a.to_csv(OUT/'FAILED_SCORING_AUDIT.csv',index=False)
        raise AssertionError('Strict outcome schema failed: see FAILED_SCORING_AUDIT.csv; no silent relabeling or removal')
    if not rows:
        empty=roster.iloc[:0].copy()
        return empty,a,{}
    data=roster[['participant_id','target']].merge(pd.DataFrame(rows),on='participant_id',how='inner',validate='one_to_one')
    nh=subset_csv(NIH,[nih_orig[c] for c in ['EID']+NIH_ALL],nih_orig['EID'],ids);nh.columns=nh.columns.str.strip()
    duplicate=set(nh.loc[nh.participant_id.duplicated(False),'participant_id']);assert not duplicate&strict_ids,'Strict NIH duplicate IDs';nh=nh[~nh.participant_id.isin(duplicate)]
    for c in NIH_ALL:
        x=pd.to_numeric(nh[c],errors='coerce').replace([np.inf,-np.inf],np.nan);nh[c]=x.where(x>0 if c in NIH2 else x>=0)
    ag=subset_csv(AGE,['participant_id','age'],'participant_id',ids,sep='\t');ag.age=pd.to_numeric(ag.age,errors='coerce');ag=ag.dropna(subset=['age']);g=ag.groupby('participant_id').age;ag=g.first().where(g.nunique()==1).rename('age').reset_index()
    data=data.merge(nh[['participant_id']+NIH_ALL],on='participant_id',how='left',validate='one_to_one').merge(ag,on='participant_id',how='left',validate='one_to_one')
    core=data.participant_id.isin(strict_ids);assert data.loc[core,NIH2+OUTCOME+['age']].notna().all().all() and set(data.loc[core,'participant_id'])==strict_ids
    # Extra SAAT training examples require valid outcome and age coverage; NIH-only expansion handled separately.
    data=data.loc[core|data[OUTCOME+['age']].notna().all(axis=1)].reset_index(drop=True)
    for spec in TASK_SPECS:
        x=subset_csv(spec['path'],[spec['id']]+spec['cols'],spec['id'],ids);cols=[]
        for j,c in enumerate(spec['cols']):
            name=f'EXTRA_{spec["task"]}_{j:03d}';x[name]=pd.to_numeric(x[c],errors='coerce').replace([np.inf,-np.inf],np.nan);cols.append(name)
        gr=x.groupby('participant_id')[cols];x=gr.first().where(gr.nunique(dropna=True)<=1).reset_index();data=data.merge(x,on='participant_id',how='left',validate='one_to_one')
    return data,a,trials
# Write audit before enforcing button interpretation gate. Source labels are not relabeled.
dev,qa,TRIALS=raw_extract(D,set(D.participant_id));assert dev.participant_id.tolist()==D.participant_id.tolist()
qa.to_csv(OUT/'DEV_SCORING_AUDIT.csv',index=False)
print('SCORING AUDIT: source outcome target fractions and button agreement')
for pre in ('sustained','impulsive'):
    frac=(qa[f'{pre}_hits']+qa[f'{pre}_misses'])/40
    print(pre,'target fraction median',frac.median(),'button1/0 agreement',qa[f'{pre}_button1_target_agreement'].mean(),qa[f'{pre}_button0_target_agreement'].mean(),'RT ranges',qa[f'{pre}_rt_min'].min(),qa[f'{pre}_rt_max'].max(),flush=True)
# Explicit categorical outcome labels provide the operational definition. If correct_button does not agree,
# report discrepancy; it may encode the required physical button rather than go/no-go. Never use it as a predictor.
print('Dictionary files',len(dict_paths),'RT units verified',VERIFIED_RT_UNITS is not None,'NIH scores preserved; window/order disabled')
if len(E):
    ext,eq,et=raw_extract(E,set());TRIALS.update(et);eq.to_csv(OUT/'EXPANSION_TASK_QC.csv',index=False)
else:ext=dev.iloc[:0].copy()
if not len(ext):ext=dev.iloc[:0].copy()
external_data=dev.iloc[:0].copy()
if len(external):
    external_data,external_qc,external_trials=raw_extract(external,set());TRIALS.update(external_trials);external_qc.to_csv(OUT/'EXTERNAL_TASK_QC.csv',index=False)
    if not len(external_data):external_data=dev.iloc[:0].copy()
    external_data.to_csv(OUT/'EXTERNAL_TRAINING_FEATURES.csv',index=False)
    print('Eligible authorized external training',len(external_data),external_data.target.value_counts().to_dict())
assert set(ext.participant_id)<=extra_ids and not set(ext.participant_id)&(set(dev.participant_id)|lock|QC13)
print('Eligible extended training',len(ext),ext.target.value_counts().to_dict(),flush=True)
pd.DataFrame({'participant_id':sorted(extra_ids)}).assign(label_verified=lambda x:x.participant_id.isin(E.participant_id),eligible=lambda x:x.participant_id.isin(ext.participant_id)).to_csv(OUT/'EXPANSION_COVERAGE.csv',index=False)
dev.to_csv(OUT/'DEVELOPMENT_BEHAVIOR_FEATURES.csv',index=False);ext.to_csv(OUT/'EXTENDED_TRAINING_FEATURES.csv',index=False)
np.savez_compressed(OUT/'DEVELOPMENT_HIT_LOGRT.npz',participant_id=dev.participant_id.to_numpy(str),logrt=np.stack([TRIALS[p] for p in dev.participant_id]))
# Exact historical baselines A and B, and C's original spline-scale heuristic as a comparator only.
blocks={'NIH2_SAAT14':NIH2+OUTCOME,'SAAT14':OUTCOME}
PSY=[f'{c}_P_{k}' for c in ('sustained','impulsive') for k in ('dprime','criterion','logrt','logrt_sd','slow')]+['P_diff_dprime','P_diff_logrt']
EXTRA=[c for c in dev if c.startswith('EXTRA_')]
# All additional fields must pass fold-local >=80% coverage and variance check. No missingness indicators.
# Empirical Bayes: pooled rates with fixed prior strength 6; shrink logRT moments toward pooled participant moments.
def psych_fit(data):
    out={}
    for j,c in enumerate(('sustained','impulsive')):
        h,m,fa,cr=(data[f'{c}_{x}'].to_numpy(float) for x in ('h','m','fa','cr'))
        hit=float(np.clip(np.mean(h/(h+m)),.02,.98));false=float(np.clip(np.mean(fa/(fa+cr)),.02,.98))
        z=np.stack([TRIALS[p][j] for p in data.participant_id]);finite=z[np.isfinite(z)];assert len(finite)>0
        lo,hi=np.quantile(finite,[.01,.99]);z=np.clip(z,lo,hi);n=np.isfinite(z).sum(1);s=np.nansum(z,1);mu=float(np.mean(s[n>0]/n[n>0]));var=float(max(np.mean(np.nansum((z-mu)**2,1)[n>0]/n[n>0]),1e-4));tail=float(np.quantile(finite,.85));out[c]=dict(hit=hit,false=false,lo=lo,hi=hi,mu=mu,var=var,tail=tail,tail_p=float(np.mean(finite>tail)))
    return out

def psych_transform(o,data,strength=6.):
    d=data.copy()
    for j,c in enumerate(('sustained','impulsive')):
        a=o[c];h,m,fa,cr=(d[f'{c}_{x}'].to_numpy(float) for x in ('h','m','fa','cr'));ph=(h+strength*a['hit'])/(h+m+strength);pf=(fa+strength*a['false'])/(fa+cr+strength);zh=ndtri(ph);zf=ndtri(pf)
        z=np.stack([TRIALS[p][j] for p in d.participant_id]);z=np.clip(z,a['lo'],a['hi']);n=np.isfinite(z).sum(1);mu=(np.nansum(z,1)+strength*a['mu'])/(n+strength);second=(np.nansum(z*z,1)+strength*(a['var']+a['mu']**2))/(n+strength);sd=np.sqrt(np.maximum(second-mu*mu,1e-6));tail=((z>a['tail']).sum(1)+strength*a['tail_p'])/(n+strength)
        for k,v in zip(('dprime','criterion','logrt','logrt_sd','slow'),(zh-zf,-.5*(zh+zf),mu,np.log(sd),tail)):d[f'{c}_P_{k}']=v
    d['P_diff_dprime']=d.impulsive_P_dprime-d.sustained_P_dprime;d['P_diff_logrt']=d.impulsive_P_logrt-d.sustained_P_logrt
    return d

def norm_design():
    return make_pipeline(SplineTransformer(n_knots=3,degree=2,knots='uniform',extrapolation='constant',include_bias=False),StandardScaler(),Ridge(alpha=12.))

def pre_fit(data,cols,mode):
    cols=[c for c in cols if data[c].notna().mean()>=.8 and data[c].nunique(dropna=True)>1]
    if not cols:return None,np.zeros((len(data),1))
    a=data[['age']].to_numpy(float);o=dict(cols=cols,items=[])
    for c in cols:
        v=data[c].to_numpy(float);ok=np.isfinite(v);x=v[ok];med=float(np.median(x));lo,hi=np.quantile(x,[.01,.99]);v=np.clip(v,lo,hi);mu=scale=None;floor=1.;global_sd=1.
        # NIH and extra scores untouched by age normalization absent exact uncorrected score semantics.
        if mode!='raw' and (c in OUTCOME or c in PSY):
            mu=norm_design().fit(a[ok],v[ok]);res=v[ok]-mu.predict(a[ok]);global_sd=float(max(np.sqrt(np.mean(res**2)),1e-6));floor=.5*global_sd
            if mode=='norm':
                # E[residual^2 | age], regularized positive variance. Fit out-of-fold residuals on training only.
                ix=np.flatnonzero(ok);rr=np.empty(len(ix));from sklearn.model_selection import KFold
                for tr,va in KFold(3,shuffle=True,random_state=SEED).split(ix):
                    f=norm_design().fit(a[ix[tr]],v[ix[tr]]);rr[va]=v[ix[va]]-f.predict(a[ix[va]])
                global_sd=float(max(np.sqrt(np.mean(rr**2)),1e-6));floor=.5*global_sd;scale=norm_design().fit(a[ok],np.minimum((rr/global_sd)**2,9.))
        o['items'].append(dict(med=med,lo=lo,hi=hi,mu=mu,scale=scale,global_sd=global_sd,floor=floor))
    x=pre_values(o,data);o['scaler']=StandardScaler().fit(x);return o,o['scaler'].transform(x)

def pre_values(o,data):
    a=data[['age']].to_numpy(float);xx=[]
    for c,b in zip(o['cols'],o['items']):
        x=data[c].to_numpy(float);ok=np.isfinite(x);x=np.clip(np.where(ok,x,b['med']),b['lo'],b['hi'])
        if b['mu'] is not None:
            x=x-b['mu'].predict(a);x[~ok]=0.
            if b['scale'] is not None:x=x/(b['global_sd']*np.sqrt(np.clip(b['scale'].predict(a),.25,4.)))
        xx.append(x)
    return np.column_stack(xx)

def pre_predict(o,data):return np.zeros((len(data),1)) if o is None else o['scaler'].transform(pre_values(o,data))
# Small, predefined model catalogue. TabPFN is conditional on local access to package/weights.
TABPFN=None
try:
    if importlib.util.find_spec('tabpfn') is None and TRY_TABPFN_INSTALL:
        subprocess.run([sys.executable,'-m','pip','install','-q','tabpfn'],check=True,timeout=300)
    from tabpfn import TabPFNClassifier
    probe=TabPFNClassifier(device=str(DEVICE),n_estimators=2,random_state=SEED)
    rng=np.random.default_rng(SEED);px=rng.normal(size=(24,4));py=np.tile([0,1],12);probe.fit(px,py);assert np.isfinite(probe.predict_proba(px[:2])).all();del probe
    TABPFN=TabPFNClassifier
except Exception as exc:print('TabPFN unavailable (package/weights/access):',repr(exc),flush=True)
print('Classifier availability: CatBoost',CatBoostClassifier is not None,'TabPFN',TABPFN is not None)
class TinyRes(nn.Module):
    def __init__(self,d):
        super().__init__();self.inp=nn.Sequential(nn.Linear(d,16),nn.LayerNorm(16),nn.GELU());self.blocks=nn.ModuleList([nn.Sequential(nn.LayerNorm(16),nn.Linear(16,16),nn.GELU(),nn.Dropout(.25),nn.Linear(16,16)) for _ in range(2)]);self.out=nn.Sequential(nn.LayerNorm(16),nn.Linear(16,1))
    def forward(self,x):
        h=self.inp(x)
        for b in self.blocks:h=h+b(h)
        return self.out(h).squeeze(-1)

def model_fit(x,y,kind):
    y=np.asarray(y,int);x=np.asarray(x,float);assert np.isfinite(x).all() and set(y)=={0,1}
    if kind=='RDA':
        # Fixed regularization: blend within-class covariance with pooled and diagonal targets.
        means=[x[y==k].mean(0) for k in (0,1)];covs=[np.atleast_2d(np.cov(x[y==k],rowvar=False,ddof=1)) for k in (0,1)];pool=sum(covs)/2
        covs=[.5*c+.5*pool for c in covs];covs=[.5*c+.5*np.diag(np.diag(c))+.05*np.eye(x.shape[1]) for c in covs]
        return dict(kind=kind,means=means,chol=[np.linalg.cholesky(c) for c in covs])
    if kind=='RESNN':
        xx=torch.as_tensor(x,dtype=torch.float32,device=DEVICE);yy=torch.as_tensor(y,dtype=torch.float32,device=DEVICE);w=torch.as_tensor(compute_sample_weight('balanced',y),dtype=torch.float32,device=DEVICE);states=[];logs=[]
        for seed in (SEED,SEED+1,SEED+2):
            torch.manual_seed(seed);net=TinyRes(x.shape[1]).to(DEVICE);opt=torch.optim.AdamW(net.parameters(),lr=.001,weight_decay=.05);rng=np.random.default_rng(seed)
            for epoch in range(20):
                net.train()
                for ix in np.array_split(rng.permutation(len(y)),max(1,int(np.ceil(len(y)/64)))):
                    idx=torch.as_tensor(ix,device=DEVICE);opt.zero_grad(set_to_none=True);loss=(nn.functional.binary_cross_entropy_with_logits(net(xx[idx]),yy[idx],reduction='none')*w[idx]).mean();assert torch.isfinite(loss);loss.backward();nn.utils.clip_grad_norm_(net.parameters(),2.,error_if_nonfinite=True);opt.step()
            net.eval()
            with torch.no_grad():p=torch.sigmoid(net(xx)).cpu().numpy()
            logs.append(dict(seed=seed,train_auc=float(roc_auc_score(y,p)),sd=float(p.std())))
            states.append({k:v.detach().cpu().numpy().copy() for k,v in net.state_dict().items()})
        return dict(kind=kind,dim=x.shape[1],states=states,diagnostics=logs)
    if kind=='LR':m=LogisticRegression(C=.1,class_weight='balanced',solver='liblinear',max_iter=2000)
    elif kind=='ELASTIC':m=LogisticRegression(C=.1,penalty='elasticnet',l1_ratio=.35,solver='saga',class_weight='balanced',random_state=SEED,max_iter=3000)
    elif kind=='LDA':m=LinearDiscriminantAnalysis(solver='lsqr',shrinkage='auto',priors=[.5,.5])
    elif kind=='GAM':m=make_pipeline(SplineTransformer(n_knots=3,degree=2,knots='uniform',include_bias=False,extrapolation='constant'),StandardScaler(),LogisticRegression(C=.03,class_weight='balanced',solver='liblinear',max_iter=2000))
    elif kind=='CAT':m=CatBoostClassifier(iterations=100,depth=3,learning_rate=.04,l2_leaf_reg=15,auto_class_weights='Balanced',random_seed=SEED,verbose=False,thread_count=1,allow_writing_files=False)
    elif kind=='TABPFN':m=TABPFN(device=str(DEVICE),n_estimators=2,random_state=SEED)
    else:raise ValueError(kind)
    m.fit(x,y);return dict(kind=kind,model=m)

def model_predict(o,x):
    x=np.asarray(x,float);kind=o['kind']
    if kind=='RDA':
        scores=[]
        for mu,L in zip(o['means'],o['chol']):
            z=solve_triangular(L,(x-mu).T,lower=True);scores.append(-.5*(z*z).sum(0)-np.log(np.diag(L)).sum())
        return expit(scores[1]-scores[0])
    if kind=='RESNN':
        xx=torch.as_tensor(x,dtype=torch.float32,device=DEVICE);pred=[]
        for state in o['states']:
            m=TinyRes(o['dim']).to(DEVICE);m.load_state_dict({k:torch.as_tensor(v) for k,v in state.items()});m.eval()
            with torch.no_grad():pred.append(torch.sigmoid(m(xx)).cpu().numpy())
        return np.mean(pred,0)
    return o['model'].predict_proba(x)[:,list(o['model'].classes_).index(1)]
# Behavior-C exact previous preprocessing is retained as a legacy reference (not the proposed new normalization).
def legacy_c_fit(data):
    cols=OUTCOME;imp=SimpleImputer(strategy='median',keep_empty_features=True);x=imp.fit_transform(data[cols].to_numpy(float));lo,hi=np.quantile(x,[.01,.99],axis=0);x=np.clip(x,lo,hi);a=data[['age']].to_numpy(float)
    def old_design():return make_pipeline(SplineTransformer(n_knots=4,degree=2,knots='quantile',extrapolation='constant',include_bias=False),StandardScaler(),Ridge(alpha=15.))
    mu=old_design().fit(a,x);x=x-mu.predict(a);gs=np.maximum(np.sqrt(np.mean(x*x,axis=0)),1e-6);var=old_design().fit(a,np.log(np.maximum(np.abs(x)/gs,.1)));x=x/np.exp(np.clip(.5*var.predict(a),-.5,.5));sc=StandardScaler().fit(x);m=LogisticRegression(C=.03,class_weight='balanced',solver='liblinear',max_iter=2000,random_state=SEED).fit(sc.transform(x).astype(np.float32),data.target.to_numpy(int));return dict(imp=imp,lo=lo,hi=hi,mu=mu,var=var,sc=sc,model=m)

def legacy_c_pred(o,data):
    a=data[['age']].to_numpy(float);x=np.clip(o['imp'].transform(data[OUTCOME].to_numpy(float)),o['lo'],o['hi'])-o['mu'].predict(a);x=x/np.exp(np.clip(.5*o['var'].predict(a),-.5,.5));return o['model'].predict_proba(o['sc'].transform(x).astype(np.float32))[:,1]

REFS={'BEHAVIOR_A':dict(block='NIH2_SAAT14',adjust=False,model='LR',C=.1),'BEHAVIOR_B':dict(block='SAAT14',adjust=True,model='LR',C=.1),'BEHAVIOR_C':None}
BLOCKS={'PSY':PSY,'PSY_NIH2':PSY+NIH2,'PSY_NIH4':PSY+NIH_ALL,'OUT_NIH2':OUTCOME+NIH2,'OUT':OUTCOME,'NIH':NIH_ALL}
if EXTRA:BLOCKS['PSY_EXTRA']=PSY+NIH_ALL+EXTRA
REC={}
def add_recipe(block,mode,kind):REC[f'{block}_{mode}_{kind}']=dict(block=block,mode=mode,kind=kind)
# Compare three norm methods with LR for core representations, plus eight families on compact inputs.
for b in ('PSY','PSY_NIH2','PSY_NIH4','OUT_NIH2','OUT')+ (('PSY_EXTRA',) if EXTRA else ()):
    for mode in ('raw','spline','norm'):add_recipe(b,mode,'LR')
for kind in ('ELASTIC','LDA','RDA','GAM','CAT','RESNN','TABPFN'):
    if kind=='CAT' and CatBoostClassifier is None:continue
    if kind=='TABPFN' and TABPFN is None:continue
    for b in ('PSY_NIH2','OUT_NIH2'):
        add_recipe(b,'norm',kind)
add_recipe('NIH','raw','LR')
# Explicitly fixed experts; no classifier cherry-picking within cognitive domain.
EXPERTS={'SUSTAINED':[c for c in PSY if c.startswith('sustained_')],'IMPULSIVE':[c for c in PSY if c.startswith('impulsive_')],'NIH_EXEC':NIH2,'NIH_MEMORY':[c for c in NIH_ALL if c not in NIH2]}
EXPERTS={k:v for k,v in EXPERTS.items() if v}
if EXTRA:EXPERTS['ADDITIONAL']=EXTRA
print('Recovered V3 recipes',len(REC),'experts',list(EXPERTS),'training arms', ['STRICT']+(['EXTENDED'] if len(ext) else []),flush=True)


# FINAL study: keep the V3 recipes as fixed comparators, then focus on compact
# psychometrics and inhibition/executive experts. No test-dependent selection.
# All fits, including every fixed recipe, are serialized before test extraction.
from sklearn.cross_decomposition import PLSRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from itertools import combinations

# Inventory other potential objective task files / archive members; only use
# columns admitted by the V3 whitelist, never symptom or diagnostic scores.
inv=[]
for path in ROOT.rglob('*'):
    if not path.is_file():continue
    if re.search(r'saat|nih.?scores|flanker|boxed|spatial.?span|basic.?response|wisc|data.?dict',path.name,re.I):
        inv.append(dict(path=str(path),member='',status='FILE_REVIEW'))
    if path.suffix.lower()=='.zip':
        try:
            with zipfile.ZipFile(path) as z:
                for name in z.namelist():
                    if re.search(r'saat|nih.?scores|flanker|boxed|spatial.?span|basic.?response|wisc|data.?dict',name,re.I):
                        inv.append(dict(path=str(path),member=name,status='ARCHIVE_MEMBER_REVIEW_NOT_AUTO_MERGED'))
        except (OSError,zipfile.BadZipFile):pass
pd.DataFrame(inv,columns=['path','member','status']).to_csv(OUT/'BROAD_TASK_INVENTORY.csv',index=False)

# NIH-only extra rows can train NIH experts even without SAAT or age.
extra_labels=pd.concat([E,external],ignore_index=True).drop_duplicates('participant_id')
assert extra_labels.participant_id.is_unique
assert not set(extra_labels.participant_id)&(set(D.participant_id)|lock|QC13)
extra_nih=extra_labels.copy()
if len(extra_labels):
    nh=subset_csv(NIH,[nih_orig[c] for c in ['EID']+NIH_ALL],nih_orig['EID'],set(extra_labels.participant_id));nh.columns=nh.columns.str.strip()
    nh=nh.loc[~nh.participant_id.duplicated(False)].copy()
    for c in NIH_ALL:
        x=pd.to_numeric(nh[c],errors='coerce').replace([np.inf,-np.inf],np.nan);nh[c]=x.where(x>0 if c in NIH2 else x>=0)
    extra_nih=extra_labels.merge(nh[['participant_id']+NIH_ALL],on='participant_id',how='left',validate='one_to_one')
else:
    for c in NIH_ALL:extra_nih[c]=np.nan
extra_nih['age']=np.nan
extra_saat=pd.concat([ext,external_data],ignore_index=True)
assert extra_saat.participant_id.is_unique and not set(extra_saat.participant_id)&(set(D.participant_id)|lock|QC13)
coverage=extra_labels.copy()
coverage['saat_age']=coverage.participant_id.isin(extra_saat.participant_id)
coverage['nih_exec']=coverage.participant_id.isin(extra_nih.loc[extra_nih[NIH2].notna().all(axis=1),'participant_id'])
coverage['nih_memory']=coverage.participant_id.isin(extra_nih.loc[extra_nih[[c for c in NIH_ALL if c not in NIH2]].notna().all(axis=1),'participant_id']) if len(NIH_ALL)>2 else False
coverage['both']=coverage.saat_age&coverage.nih_exec
coverage.to_csv(OUT/'TASK_SPECIFIC_EXPANSION.csv',index=False)
print('TASK-SPECIFIC EXTRA COVERAGE',coverage[['saat_age','nih_exec','nih_memory','both']].sum().to_dict(),flush=True)

# All candidate designs fixed before running any folds.
V3_REC={k:dict(v) for k,v in REC.items()}
BLOCKS.update({'IMP':EXPERTS['IMPULSIVE'],'SUST':EXPERTS['SUSTAINED'],'NIH_EXEC':NIH2,
    'IMP_NIH2':EXPERTS['IMPULSIVE']+NIH2,
    'IMP_OUT_NIH2':[c for c in OUTCOME if c.startswith('impulsive_')]+NIH2,
    'IMP_COMPACT_NIH2':[c for c in EXPERTS['IMPULSIVE'] if not c.endswith('_slow')]+NIH2})
if 'NIH_MEMORY' in EXPERTS:BLOCKS['NIH_MEMORY']=EXPERTS['NIH_MEMORY']
# Base learner recipes: preserve V3 names, exact preprocessing and model settings.
CATALOG={f'STRICT_{k}':dict(v,arm='STRICT',strength=6.) for k,v in V3_REC.items()}
def register(name,block,mode,kind,arm='STRICT',strength=6.):
    assert name not in CATALOG
    CATALOG[name]=dict(block=block,mode=mode,kind=kind,arm=arm,strength=float(strength))
for block in ('IMP','SUST','NIH_EXEC','NIH_MEMORY'):
    if block in BLOCKS:register('STRICT_EXPERT_'+block,block,'norm' if block in ('IMP','SUST') else 'raw','LR')
# V3 expert names preserved in prediction files.
for block in ('IMP','IMP_NIH2','IMP_COMPACT_NIH2','IMP_OUT_NIH2'):
    for mode in ('raw','spline','norm'):
        register(f'FOCUS_{block}_{mode}_LR',block,mode,'LR')
for block in ('PSY_NIH2','IMP_NIH2','IMP_COMPACT_NIH2'):
    for kind in ('LR003','LR03','ELASTIC','LDA','RDA','GAM','PLS','HGB'):
        # Avoid duplicates for original V3 recipes.
        if f'STRICT_{block}_norm_{kind}' not in CATALOG:register(f'FOCUS_{block}_norm_{kind}',block,'norm',kind)
    for strength in (2.,12.):register(f'FOCUS_{block}_norm_PRIOR{int(strength)}',block,'norm','LR',strength=strength)
for block in ('IMP_NIH2','IMP_COMPACT_NIH2'):
    for kind in ('RESNN','CAT','TABPFN'):
        if kind=='CAT' and CatBoostClassifier is None:continue
        if kind=='TABPFN' and TABPFN is None:continue
        register(f'FOCUS_{block}_norm_{kind}',block,'norm',kind)
# Rank normalization reduces leverage of atypical measurements. Train-only empirical CDF.
for block in ('IMP_NIH2','PSY_NIH2'):
    register(f'FOCUS_{block}_norm_RANK_LR',block,'norm','RANK_LR')

def available_extra(r):
    cols=BLOCKS[r['block']]
    if all(c in NIH_ALL for c in cols):src=extra_nih
    else:src=extra_saat
    # Derived SAAT psychometrics require valid raw outcomes/RT + age; already gated above.
    need=[c for c in cols if c not in PSY]
    if not len(src) or not set(need)<=set(src.columns):return src.iloc[:0]
    return src.loc[src[need].notna().all(axis=1)].copy() if need else src.copy()
# Matched expansion arms, only when real additional usable records exist.
for key in ['STRICT_EXPERT_IMP','STRICT_EXPERT_SUST','STRICT_EXPERT_NIH_EXEC','STRICT_EXPERT_NIH_MEMORY','STRICT_PSY_NIH2_norm_LR','FOCUS_IMP_NIH2_norm_LR']:
    if key in CATALOG and len(available_extra(CATALOG[key])):
        CATALOG['EXT_'+key.removeprefix('STRICT_')]=dict(CATALOG[key],arm='EXTENDED')
print('FINAL BASE RECIPES',len(CATALOG),'expanded',sum(r['arm']=='EXTENDED' for r in CATALOG.values()),flush=True)

# V3 model_fit/model_predict used unchanged for existing families.
base_model_fit=model_fit;base_model_predict=model_predict
from sklearn.preprocessing import QuantileTransformer

def final_model_fit(x,y,kind):
    if kind in ('LR003','LR03','PLS','HGB','RANK_LR'):
        if kind in ('LR003','LR03'):
            m=LogisticRegression(C=.03 if kind=='LR003' else .3,class_weight='balanced',solver='liblinear',max_iter=2000)
        elif kind=='PLS':
            # PLS fitted solely on training labels; shrink classifier on latent dimensions.
            pls=PLSRegression(n_components=min(3,x.shape[1],len(y)-1),scale=False)
            z=pls.fit_transform(x,y)[0];sc=StandardScaler().fit(z);lr=LogisticRegression(C=.1,class_weight='balanced',solver='liblinear').fit(sc.transform(z),y)
            return dict(kind='FINAL_PLS',pls=pls,sc=sc,model=lr)
        elif kind=='HGB':
            m=HistGradientBoostingClassifier(max_iter=60,learning_rate=.04,max_leaf_nodes=3,min_samples_leaf=20,l2_regularization=15,early_stopping=False,random_state=SEED)
            m.fit(x,y,sample_weight=compute_sample_weight('balanced',y));return dict(kind='HGB',model=m)
        else:
            m=make_pipeline(QuantileTransformer(n_quantiles=min(64,len(y)),output_distribution='normal',random_state=SEED),LogisticRegression(C=.1,class_weight='balanced',solver='liblinear',max_iter=2000))
        m.fit(x,y);return dict(kind=kind,model=m)
    return base_model_fit(x,y,kind)
def final_model_predict(o,x):
    if o['kind']=='FINAL_PLS':return o['model'].predict_proba(o['sc'].transform(o['pls'].transform(x)))[:,1]
    return base_model_predict(o,x)

# cache fold-local psychometric and preprocessing fits. Extra NIH-only participants
# need no SAAT tensors. Never include outer/inner validation or locked IDs in fits.
def train_for(r,tr):
    a=available_extra(r) if r['arm']=='EXTENDED' else tr.iloc[:0]
    assert not set(a.participant_id)&(set(D.participant_id)|lock|QC13)
    b=pd.concat([tr,a],ignore_index=True) if len(a) else tr.reset_index(drop=True)
    assert b.participant_id.is_unique and not set(b.participant_id)&(lock|QC13)
    return b

def fit_batch(tr,va=None,keys=None):
    keys=list(CATALOG) if keys is None else keys
    if va is not None:assert not set(tr.participant_id)&set(va.participant_id)
    ps_cache={};pre_cache={};objs={};pred={}
    for key in keys:
        r=CATALOG[key];cols=BLOCKS[r['block']];a=train_for(r,tr);y=a.target.to_numpy(int)
        ids=tuple(a.participant_id);use_ps=any(c in PSY for c in cols)
        tag=(ids,r['strength'] if use_ps else None)
        if tag not in ps_cache:
            ps=psych_fit(a) if use_ps else None
            x=psych_transform(ps,a,r['strength']) if use_ps else a
            v=psych_transform(ps,va,r['strength']) if use_ps and va is not None else va
            ps_cache[tag]=(ps,x,v)
        ps,x,v=ps_cache[tag]
        prekey=(tag,tuple(cols),r['mode'])
        if prekey not in pre_cache:
            pre,z=pre_fit(x,cols,r['mode']);assert pre is not None, key
            pre_cache[prekey]=(pre,z,pre_predict(pre,v) if va is not None else None)
        pre,z,w=pre_cache[prekey];m=final_model_fit(z,y,r['kind'])
        objs[key]=dict(psych=ps,pre=pre,model=m,recipe=r,training_ids=list(ids))
        if va is not None:
            pred[key]=np.asarray(final_model_predict(m,w),float);assert pred[key].shape==(len(va),) and np.isfinite(pred[key]).all(),key
    for key,r in REFS.items():
        m=legacy_c_fit(tr) if r is None else fit_baseline(tr,r);objs[key]=m
        if va is not None:pred[key]=legacy_c_pred(m,va) if r is None else predict_baseline(m,va)
    return pred,objs

def predict_batch(objs,data):
    pred={};cache={}
    for key,m in objs.items():
        if key in REFS:pred[key]=legacy_c_pred(m,data) if key=='BEHAVIOR_C' else predict_baseline(m,data);continue
        r=m['recipe'];ps=m['psych'];tag=(id(ps),r['strength'])
        if tag not in cache:cache[tag]=psych_transform(ps,data,r['strength']) if ps is not None else data
        pred[key]=np.asarray(final_model_predict(m['model'],pre_predict(m['pre'],cache[tag])),float)
        assert pred[key].shape==(len(data),) and np.isfinite(pred[key]).all(),key
    return pred


# Three frozen behavioral recipes only.
BEHAVIOR_KEYS={'BEH_D':'FOCUS_IMP_NIH2_norm_LR03','BEH_E':'FOCUS_IMP_NIH2_norm_RDA','BEH_F':'STRICT_EXPERT_IMP'}
assert set(BEHAVIOR_KEYS.values())<=set(CATALOG)
CATALOG={k:CATALOG[k] for k in BEHAVIOR_KEYS.values()}
REFS={}


# ======= MULTIMODAL FUSION: no archived OOF used as training features =======
import io, itertools, copy
from collections import defaultdict
import nibabel as nib
from sklearn.metrics.pairwise import linear_kernel, rbf_kernel
from scipy.optimize import minimize
from scipy.special import logit

# Four fixed fusion families; no historical test based decisions.
# MRI caches are subject-wise deterministic image representations.
CACHE_MANIFEST={'regional': {'archive': 'HBN_MRI_STRICT310_REGIONAL_FFT_20261124_034133.zip', 'sha256': {'DEVELOPMENT_FEATURES.npz': '55d2c86ef3b044080c1536bcea0c115107e647398db09522f96c2e3c5b049475', 'RETROSPECTIVE_TEST_FEATURES.npz': '760950003e2510a75fcba7ffb3f4d687ace0a41263d2b82fe3cace57dacc671c', 'MRI_SITE_AND_DEMOGRAPHIC_PROVENANCE.csv': '728f1a2c138fd8bee649f22a730cde2815693f9b151f1149791e5a1f5d6f7e1a', 'STRICT_DEVELOPMENT_310_ROSTER.csv': '7c02035e70b3a277a635940e0cfa9786bddfd70e9b68d031370c99d691fe6255', 'STRICT_TEST_80_ROSTER.csv': '177ff5eed55de1f4ce4705d33e052f2a2fa8c3d79e17eb815c7e357ea34a9ba9', 'FOLDS_USED.csv': '3a7effe25570cb2117a60178c5b0d371d279bc89a7301c18a53b1b8fd908bf12'}}, 'deep': {'archive': 'HBN_MRI_STRICT310_DEEP_KERNEL_20261124_035908.zip', 'sha256': {'DEVELOPMENT_FEATURES.npz': '55d2c86ef3b044080c1536bcea0c115107e647398db09522f96c2e3c5b049475', 'RETROSPECTIVE_TEST_FEATURES.npz': '760950003e2510a75fcba7ffb3f4d687ace0a41263d2b82fe3cace57dacc671c', 'MRI_SITE_AND_DEMOGRAPHIC_PROVENANCE.csv': '728f1a2c138fd8bee649f22a730cde2815693f9b151f1149791e5a1f5d6f7e1a', 'STRICT_DEVELOPMENT_310_ROSTER.csv': '7c02035e70b3a277a635940e0cfa9786bddfd70e9b68d031370c99d691fe6255', 'STRICT_TEST_80_ROSTER.csv': '177ff5eed55de1f4ce4705d33e052f2a2fa8c3d79e17eb815c7e357ea34a9ba9', 'FOLDS_USED.csv': '3a7effe25570cb2117a60178c5b0d371d279bc89a7301c18a53b1b8fd908bf12', 'DEVELOPMENT_MEDNET1024.npy': '73c36a9cd910d51a1f68458be129fa0ab7e7f88b2513995299dde32e31c90977', 'RETROSPECTIVE_TEST_MEDNET1024.npy': '353f8811bd5acd8c3a88cec251f597fe8522960156ca7a8811ef06133f423e40'}}}

CACHE = {key: RESEARCH_SETTINGS[key + "_cache"] for key in CACHE_MANIFEST}
def cache_bytes(key,name):
    p=CACHE[key]
    if p.is_dir():a=(p/name).read_bytes()
    else:
        with zipfile.ZipFile(p) as z:a=z.read(name)
    assert hashlib.sha256(a).hexdigest()==CACHE_MANIFEST[key]['sha256'][name],f'Cache provenance mismatch: {p}/{name}'
    return a

def cache_csv(key,name):return pd.read_csv(io.BytesIO(cache_bytes(key,name)))
for key in CACHE:
    f=cache_csv(key,'FOLDS_USED.csv')
    assert f.sort_values(['repeat','participant_id']).reset_index(drop=True).equals(fold_df[f.columns].sort_values(['repeat','participant_id']).reset_index(drop=True))
    for frame,name in [(D,'STRICT_DEVELOPMENT_310_ROSTER.csv'),(T,'STRICT_TEST_80_ROSTER.csv')]:
        a=cache_csv(key,name);assert a.equals(frame[['participant_id','target']].reset_index(drop=True))
print('PASS: both MRI caches have exact roster and fold identities',flush=True)
META_COLS=['age','age_squared','sex_male','SITE_HBNsiteCBIC|VNavNorm','SITE_HBNsiteRU|HCP','log_tiv']
FEATURES=[f'EC_{r}_{band}_{unit}' for r in ('frontal','central','temporal','parietal') for band in ('delta','theta','alpha','beta') for unit in ('log10_uV2','relative')]+['posterior_EC_alpha_log10_uV2','posterior_EC_IAF_hz','posterior_EC_IAF_peak_height','posterior_EC_aperiodic_exponent','posterior_EC_aperiodic_offset']

def load_eeg(frame):
    x=subset_csv(eeg_path,['participant_id','target','posterior_EC_IAF_fit_ok']+FEATURES,'participant_id',set(frame.participant_id))
    assert x.participant_id.is_unique and set(x.participant_id)==set(frame.participant_id)
    x=x.set_index('participant_id').loc[frame.participant_id]
    assert np.array_equal(pd.to_numeric(x.target).to_numpy(int),frame.target.to_numpy(int))
    a=x[FEATURES].apply(pd.to_numeric,errors='coerce').replace([np.inf,-np.inf],np.nan)
    a.loc[~truthful(x.posterior_EC_IAF_fit_ok),['posterior_EC_IAF_hz','posterior_EC_IAF_peak_height']]=np.nan
    assert a.shape==(len(frame),37);return a.to_numpy(float)

def load_mri_cache(frame,part):
    out={}
    for key in CACHE:
        z=np.load(io.BytesIO(cache_bytes(key,part+'_FEATURES.npz')),allow_pickle=False)
        ids=z['participant_id'].astype(str);assert len(set(ids))==len(ids) and set(ids)==set(frame.participant_id)
        ix=pd.Index(ids).get_indexer(frame.participant_id);assert (ix>=0).all()
        cols=['ATLAS_FOCUSED_GM'] if key=='regional' else ['GLOBAL_DCT85','ATLAS_FOCUSED_GM','GRID_GM']
        out[key]={k:z[k][ix].copy() for k in cols}
        if key=='deep':
            a=np.load(io.BytesIO(cache_bytes(key,part+'_MEDNET1024.npy')),allow_pickle=False)
            assert a.shape==(len(ids),1024);out[key]['MEDNET1024']=a[ix].copy()
    m=cache_csv('regional','MRI_SITE_AND_DEMOGRAPHIC_PROVENANCE.csv').set_index('participant_id')
    m2=cache_csv('deep','MRI_SITE_AND_DEMOGRAPHIC_PROVENANCE.csv').set_index('participant_id')
    z=m.loc[frame.participant_id,META_COLS].to_numpy(float);z2=m2.loc[frame.participant_id,META_COLS].to_numpy(float)
    assert np.isfinite(z).all() and np.array_equal(z,z2)
    assert all(np.isfinite(a).all() for rep in out.values() for a in rep.values())
    return out,z,m.loc[frame.participant_id,'site_acq'].to_numpy(str)

from collections import Counter

MRI_ROOT = RESEARCH_SETTINGS["mri_root"]

inventory_paths=sorted(MRI_ROOT.rglob('deepmriprep_outputs.csv'))
inventory_tables=[]
for inventory_path in inventory_paths:
    t=pd.read_csv(inventory_path,low_memory=False)
    t['__inventory_path']=str(inventory_path)
    inventory_tables.append(t)
inventory=(pd.concat(inventory_tables,ignore_index=True,sort=False)
           if inventory_tables else pd.DataFrame())
print('MRI inventory CSV files:',len(inventory_paths),'rows:',len(inventory))
print('Inventory columns:',list(inventory.columns))

# Map the stored image BASENAME to a participant from its T1 inventory record.
# This also handles numeric retry names that contain no NDAR in their path.
name_id=defaultdict(set)
if 't1' in inventory:
    for row in inventory.itertuples(index=False):
        t1=getattr(row,'t1',None)
        person=pid(t1)
        if not person: continue
        for k in ('mwp1','mwp2','s6mwp1','s8mwp1'):
            val=getattr(row,k,None)
            if pd.notna(val) and str(val).strip():
                basename=str(val).replace('\\','/').rstrip('/').split('/')[-1].lower()
                name_id[(k,basename)].add(person)

map_paths=defaultdict(list)
map_stats=Counter()
map_ambiguities=[]
map_examples=[]
for p in MRI_ROOT.rglob('*'):
    if not p.is_file() or not p.name.lower().endswith(('.nii','.nii.gz')):
        continue
    m=re.match(r'^(s6mwp1|s8mwp1|mwp1|mwp2)(?=sub|[._-])',p.name.lower())
    if not m: continue
    k=m.group(1)
    direct={q.group(0).upper() for q in ID_RE.finditer(str(p))}
    evidence=name_id.get((k,p.name.lower()),set())
    if len(direct)==1 and (not evidence or next(iter(direct)) in evidence):
        person=next(iter(direct)); mapping='path_id'
    elif len(direct)==0 and len(evidence)==1:
        person=next(iter(evidence)); mapping='inventory_basename'
    else:
        person=None; mapping='unresolved_or_conflict'
        map_ambiguities.append(dict(path=str(p),map=k,
                                    direct_ids=sorted(direct),inventory_ids=sorted(evidence)))
    map_stats[(k,mapping)]+=1
    if len(map_examples)<8:map_examples.append((p.name,mapping,person))
    if person:map_paths[(person,k)].append(p)

print('MRI map matching summary:',dict(map_stats))
print('Map-name samples:',map_examples)
if map_ambiguities:
    pd.DataFrame(map_ambiguities).to_csv(OUT/'MRI_UNRESOLVED_MAP_CANDIDATES.csv',index=False)
    print('Unresolved/conflicting MRI paths:',len(map_ambiguities),
          'examples:',map_ambiguities[:5])

missing=[]
duplicate=[]
for participant in cohort.participant_id:
    for k in ('mwp1','mwp2','s6mwp1','s8mwp1'):
        paths=map_paths[(participant,k)]
        if not paths:missing.append(dict(participant_id=participant,kind=k,
                                         partition='DEV' if participant in set(D.participant_id) else 'TEST',
                                         qc13=participant in QC13))
        elif len(paths)>1:duplicate.append(dict(participant_id=participant,kind=k,
                                                 paths=' | '.join(map(str,paths))))
if missing:
    pd.DataFrame(missing).to_csv(OUT/'MRI_MISSING_MAPS.csv',index=False)
    print('MISSING MRI MAPS:',len(missing),'first 20:',missing[:20])
if duplicate:
    pd.DataFrame(duplicate).to_csv(OUT/'MRI_DUPLICATE_MAPS.csv',index=False)
    print('DUPLICATE MRI MAPS:',len(duplicate),'first 10:',duplicate[:10])
assert not missing and not duplicate, (
    f'MRI map coverage incomplete: {len(missing)} missing, {len(duplicate)} duplicates. '
    f'Check {OUT}/MRI_MISSING_MAPS.csv and inventory diagnostic prints. '
    'Do not silently drop validation/test participants or substitute maps.'
)
D['mwp1_path']=[str(map_paths[(p,'mwp1')][0]) for p in D.participant_id]
D['mwp2_path']=[str(map_paths[(p,'mwp2')][0]) for p in D.participant_id]
T['mwp1_path']=[str(map_paths[(p,'mwp1')][0]) for p in T.participant_id]
T['mwp2_path']=[str(map_paths[(p,'mwp2')][0]) for p in T.participant_id]
assert all(Path(p).is_file() for p in D.mwp1_path)
print('PASS: unique GM/WM and 6/8mm smoothed GM maps mapped to 390 strict participants')


class EEGResidualNet(nn.Module):
    def __init__(self,d):
        super().__init__()
        self.skip=nn.Linear(d,1)
        self.branch=nn.Sequential(nn.Linear(d,8),nn.Tanh(),
              nn.Dropout(.40),nn.Linear(8,1))
        nn.init.zeros_(self.branch[-1].weight)
        nn.init.zeros_(self.branch[-1].bias)
    def forward(self,x):
        return (self.skip(x)+.25*torch.tanh(self.branch(x))).flatten()


class Prep:
    def __init__(self,kind): self.kind=kind
    def fit(self,X):
        a=np.asarray(X,dtype=float)
        self.s0=StandardScaler().fit(a)
        z=self.s0.transform(a)
        if self.kind.startswith('KNN'):
            self.imp=KNNImputer(n_neighbors=5,weights='distance',keep_empty_features=True).fit(z)
        else:
            self.imp=SimpleImputer(strategy='median',keep_empty_features=True).fit(z)
        self.s1=StandardScaler().fit(self._expand(z))
        return self
    def _expand(self,z):
        b=self.imp.transform(z)
        if self.kind.endswith('_FLAGS'):
            b=np.concatenate([b,np.isnan(z).astype(float)],axis=1)
        return b
    def transform(self,X):
        z=self.s0.transform(np.asarray(X,dtype=float))
        b=self.s1.transform(self._expand(z)).astype(np.float32)
        assert b.shape[1] in (37,74) and np.isfinite(b).all()
        return b

class TorchClassifier:
    def __init__(self,kind,seed): self.kind,self.seed=kind,int(seed)
    def fit(self,X,y,sample_weight=None):
        torch.set_num_threads(2)
        torch.manual_seed(self.seed)
        d=X.shape[1]
        if self.kind=='RESIDUAL_NN':
            self.net=EEGResidualNet(d)
            epochs=110; weight_decay=.12
        else:
            assert self.kind=='FEATURE_VECTOR_CNN' and d==37
            class Net(nn.Module):
                def __init__(self):
                    super().__init__()
                    self.conv=nn.Sequential(nn.Conv1d(1,4,5,padding=2),
                      nn.ReLU(),nn.AvgPool1d(2),nn.Conv1d(4,8,3,padding=1),
                      nn.ReLU(),nn.AdaptiveAvgPool1d(4))
                    self.head=nn.Sequential(nn.Flatten(),nn.Linear(32,8),
                      nn.ReLU(),nn.Dropout(.40),nn.Linear(8,1))
                def forward(self,x):
                    return self.head(self.conv(x.unsqueeze(1))).flatten()
            self.net=Net()
            epochs=80;weight_decay=.12
        a=torch.tensor(X,dtype=torch.float32)
        targets=torch.tensor(y,dtype=torch.float32)
        w=np.ones(len(y)) if sample_weight is None else np.asarray(sample_weight,dtype=float)
        weights=torch.tensor(w/w.mean(),dtype=torch.float32)
        opt=torch.optim.AdamW(self.net.parameters(),lr=.003,weight_decay=weight_decay)
        self.net.train()
        for _ in range(epochs):
            opt.zero_grad(set_to_none=True)
            loss=(nn.functional.binary_cross_entropy_with_logits(
                self.net(a),targets,reduction='none')*weights).mean()
            loss.backward()
            nn.utils.clip_grad_norm_(self.net.parameters(),2.0)
            opt.step()
        self.net.eval()
        return self
    def predict_proba(self,X):
        with torch.inference_mode():
            p=torch.sigmoid(self.net(torch.as_tensor(X,dtype=torch.float32))).cpu().numpy()
        return np.column_stack((1-p,p))

class MRIResidualNet(nn.Module):
    def __init__(self,d):
        super().__init__()
        self.skip=nn.Linear(d,1)
        self.res=nn.Sequential(nn.Linear(d,8),nn.Tanh(),nn.Dropout(.4),nn.Linear(8,1))
        nn.init.zeros_(self.res[-1].weight)
        nn.init.zeros_(self.res[-1].bias)
    def forward(self,x):
        return (self.skip(x)+.25*torch.tanh(self.res(x))).flatten()


class TrainFoldPrep:
    def __init__(self, mode, img_scale=1.):
        self.mode=mode
        self.img_scale=float(img_scale)
    def fit(self, X, Z):
        z=np.asarray(Z,dtype=float)
        assert z.ndim==2 and np.isfinite(z).all()
        self.zsc=StandardScaler().fit(z)
        zs=self.zsc.transform(z)
        self.ridge=None
        if self.mode!='METADATA_ONLY':
            x=np.asarray(X,dtype=float)
            self.imp=SimpleImputer(strategy='median',keep_empty_features=True).fit(x)
            a=self.imp.transform(x)
            self.kept=(a.std(axis=0)>1e-12)
            assert np.any(self.kept)
            a=a[:,self.kept]
            if self.mode in ('ADJUSTED_JOINT','ADJUSTED_IMAGE'):
                self.ridge=Ridge(alpha=10.).fit(zs,a)
                a=a-self.ridge.predict(zs)
            self.xsc=StandardScaler().fit(a)
            a=self.xsc.transform(a)*self.img_scale
        else:
            a=None
        if self.mode=='METADATA_ONLY': result=zs
        elif self.mode in ('IMAGE_ONLY','ADJUSTED_IMAGE'): result=a
        else: result=np.column_stack([a,zs])
        self.dim=result.shape[1]
        assert np.isfinite(result).all()
        return self
    def transform(self,X,Z):
        zs=self.zsc.transform(np.asarray(Z,float))
        if self.mode=='METADATA_ONLY':vec=zs
        else:
            a=self.imp.transform(np.asarray(X,float))[:,self.kept]
            if self.ridge is not None:a=a-self.ridge.predict(zs)
            a=self.xsc.transform(a)*self.img_scale
            vec=a if self.mode in ('IMAGE_ONLY','ADJUSTED_IMAGE') else np.column_stack([a,zs])
        vec=np.asarray(vec,dtype=np.float32)
        assert vec.ndim==2 and vec.shape[1]==self.dim and np.isfinite(vec).all()
        return vec

class ResidualMRI:
    def __init__(self,seed,epochs=100): self.seed=seed;self.epochs=epochs
    def fit(self,X,y,sample_weight=None):
        torch.set_num_threads(2)
        torch.manual_seed(int(self.seed))
        self.net=MRIResidualNet(X.shape[1])
        xt=torch.tensor(X,dtype=torch.float32)
        yt=torch.tensor(y,dtype=torch.float32)
        w=np.ones(len(y)) if sample_weight is None else np.asarray(sample_weight,float)
        wt=torch.tensor(w/w.mean(),dtype=torch.float32)
        opt=torch.optim.AdamW(self.net.parameters(),lr=.003,weight_decay=.15)
        self.net.train()
        for _ in range(self.epochs):
            opt.zero_grad(set_to_none=True)
            z=self.net(xt)
            loss=(nn.functional.binary_cross_entropy_with_logits(z,yt,reduction='none')*wt).mean()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(self.net.parameters(),2.)
            opt.step()
        self.net.eval()
        return self
    def predict_proba(self,X):
        with torch.inference_mode():
            p=torch.sigmoid(self.net(torch.tensor(X,dtype=torch.float32))).numpy()
        return np.column_stack([1-p,p])

def kernel_block(a,b,kind):
    if kind=='linear':return linear_kernel(a,b)/a.shape[1]
    return rbf_kernel(a,b,gamma=1./a.shape[1])

def kernel_fit(rep,Z,y,keys,meta_weight,kind,C):
    allx={**rep,'META':Z};blocks=[]; K=0.
    for key,w in [(k,(1-meta_weight)/len(keys)) for k in keys]+([('META',meta_weight)] if meta_weight else []):
        if w<=0:continue
        sc=StandardScaler().fit(allx[key]);a=sc.transform(allx[key]);a=np.clip(a,-8,8)
        K=K+w*kernel_block(a,a,kind);blocks.append((key,w,sc,a))
    model=SVC(kernel='precomputed',C=C,class_weight='balanced').fit(K,y)
    return dict(kind='KERNEL',blocks=blocks,model=model,kernel=kind)

def kernel_predict(obj,rep,Z):
    allx={**rep,'META':Z};K=0.
    for k,w,sc,a in obj['blocks']:K=K+w*kernel_block(np.clip(sc.transform(allx[k]),-8,8),a,obj['kernel'])
    return expit(obj['model'].decision_function(K))

def vbm_fit(X,Z,y,adjusted,joint,k):
    mask=np.flatnonzero((X.mean(0)>.02)&(X.std(0)>1e-5));assert len(mask)>=k
    a=X[:,mask].astype(np.float64);zs=StandardScaler().fit(Z);m=zs.transform(Z);reg=None
    if adjusted:reg=Ridge(alpha=10.).fit(m,a);a-=reg.predict(m)
    # Equal-class Welch statistic, computed only on training subjects.
    p=a[y==1];q=a[y==0]; stat=np.abs(p.mean(0)-q.mean(0))/np.sqrt(p.var(0,ddof=1)/len(p)+q.var(0,ddof=1)/len(q)+1e-10)
    sel=np.argsort(stat,kind='stable')[-k:];a=a[:,sel];xs=StandardScaler().fit(a);a=np.clip(xs.transform(a),-6,6)
    # Store only selected nuisance regression outputs, not all candidate voxels.
    coef=reg.coef_[sel].copy() if reg is not None else None;intercept=reg.intercept_[sel].copy() if reg is not None else None
    model=LogisticRegression(C=.03,solver='liblinear',class_weight='balanced',max_iter=2000).fit(np.c_[.35*a,m] if joint else a,y)
    return dict(kind='VBM',mask=mask,sel=sel,zs=zs,coef=coef,intercept=intercept,xs=xs,model=model,joint=joint)

def vbm_predict(obj,X,Z):
    a=X[:,obj['mask'][obj['sel']]].astype(np.float64);m=obj['zs'].transform(Z)
    if obj['coef'] is not None:a-=m@obj['coef'].T+obj['intercept']
    a=np.clip(obj['xs'].transform(a),-6,6);return obj['model'].predict_proba(np.c_[.35*a,m] if obj['joint'] else a)[:,1]

# Only s8 GM maps are needed for the shortlisted VBM recipe. Same grid and
# stride as the original FOUR_METHODS notebook; no reprocessing of raw MRI.
ref_img=nib.load(str(map_paths[(D.participant_id.iloc[0],'s8mwp1')][0]));REF_AFF=ref_img.affine.copy()
assert ref_img.shape==(113,137,113)
def load_s8(frame):
    v=[]
    for i,p in enumerate(frame.participant_id):
        img=nib.load(str(map_paths[(p,'s8mwp1')][0]))
        assert img.shape==ref_img.shape and np.allclose(img.affine,REF_AFF,atol=1e-4,rtol=0)
        a=img.get_fdata(dtype=np.float32,caching='unchanged');assert np.isfinite(a).all() and a.min()>=-1e-5 and a.sum()>0
        v.append(np.maximum(a[::2,::2,::2],0).ravel())
        if (i+1)%50==0 or i+1==len(frame):print('VBM volume cache',i+1,len(frame),flush=True)
    return np.stack(v)

def data_pack(frame,behavior,part):
    assert frame.participant_id.tolist()==behavior.participant_id.tolist()
    assert np.array_equal(frame.target.to_numpy(int),behavior.target.to_numpy(int))
    rep,z,site=load_mri_cache(frame,part)
    return dict(frame=frame[['participant_id','target']].copy(),behavior=behavior,eeg=load_eeg(frame),regional=rep['regional'],deep=rep['deep'],meta=z,site=site,vbm=load_s8(frame))

def take(pack,ix):
    return {k:({j:a[ix] for j,a in v.items()} if isinstance(v,dict) else v.iloc[ix].reset_index(drop=True) if isinstance(v,pd.DataFrame) else v[ix]) for k,v in pack.items()}

BASE_KEYS=['EEG_A','EEG_B','MRI_C','MRI_D','MRI_VBM','BEH_D','BEH_E','BEH_F','META_ONLY']

def base_fit(a,seed_eeg,seed_mri,tag):
    ids=set(a['frame'].participant_id);assert ids<=set(D.participant_id) and not ids&(lock|QC13)
    y=a['frame'].target.to_numpy(int);assert set(y)=={0,1}
    w=compute_sample_weight('balanced',y);z=a['meta']
    ep=Prep('MEDIAN_FLAGS').fit(a['eeg']);ex=ep.transform(a['eeg'])
    eeg_a=TorchClassifier('RESIDUAL_NN',seed_eeg[0]).fit(ex,y,sample_weight=w)
    eeg_b=LogisticRegression(C=.3,solver='liblinear',max_iter=3000,random_state=seed_eeg[1]).fit(ex,y,sample_weight=w)
    # Regional MRI C001 and C091; preserve original scale, seeds and weight.
    mp=TrainFoldPrep('METADATA_ONLY').fit(None,z)
    mc=LogisticRegression(C=.03,solver='liblinear',max_iter=4000,random_state=seed_mri[0]).fit(mp.transform(None,z),y,sample_weight=w)
    xp=TrainFoldPrep('JOINT',.35).fit(a['regional']['ATLAS_FOCUSED_GM'],z)
    xc=ResidualMRI(seed_mri[1]).fit(xp.transform(a['regional']['ATLAS_FOCUSED_GM'],z),y,sample_weight=w)
    md=kernel_fit(a['deep'],z,y,['GLOBAL_DCT85','ATLAS_FOCUSED_GM','GRID_GM','MEDNET1024'],.75,'linear',1.)
    # VBM blend uses original float64 metadata baseline (not regional float32).
    vs=StandardScaler().fit(z);vm=LogisticRegression(C=.03,solver='liblinear',class_weight='balanced',max_iter=4000).fit(vs.transform(z),y)
    vb=vbm_fit(a['vbm'],z,y,True,True,256)
    _,beh=fit_batch(a['behavior'],keys=list(BEHAVIOR_KEYS.values()))
    return dict(ep=ep,eeg_a=eeg_a,eeg_b=eeg_b,mp=mp,mc=mc,xp=xp,xc=xc,md=md,vs=vs,vm=vm,vb=vb,beh=beh,training_ids=sorted(ids),tag=tag)

def base_predict(o,a):
    assert not set(o['training_ids'])&set(a['frame'].participant_id)
    x=o['ep'].transform(a['eeg']);z=a['meta']
    meta=o['mc'].predict_proba(o['mp'].transform(None,z))[:,1]
    c=o['xc'].predict_proba(o['xp'].transform(a['regional']['ATLAS_FOCUSED_GM'],z))[:,1]
    vmeta=o['vm'].predict_proba(o['vs'].transform(z))[:,1]
    out={'EEG_A':o['eeg_a'].predict_proba(x)[:,1],'EEG_B':o['eeg_b'].predict_proba(x)[:,1],
         'MRI_C':.75*meta+.25*c,'MRI_D':kernel_predict(o['md'],a['deep'],z),
         'MRI_VBM':.75*vmeta+.25*vbm_predict(o['vb'],a['vbm'],z),'META_ONLY':meta}
    b=predict_batch(o['beh'],a['behavior']);out.update({k:b[v] for k,v in BEHAVIOR_KEYS.items()})
    assert set(out)==set(BASE_KEYS) and all(v.shape==(len(z),) and np.isfinite(v).all() and ((v>=0)&(v<=1)).all() for v in out.values())
    return pd.DataFrame(out)[BASE_KEYS].to_numpy(float)

# 18 trimodal and 21 bimodal tuples. Branch order fixed by modality;
# permuting columns is not a scientifically distinct architecture.
E_KEYS=BASE_KEYS[:2];M_KEYS=BASE_KEYS[2:5];B_KEYS=BASE_KEYS[5:8]
TRIPLES=list(itertools.product(E_KEYS,M_KEYS,B_KEYS))
PAIRS=list(itertools.product(E_KEYS,M_KEYS))+list(itertools.product(E_KEYS,B_KEYS))+list(itertools.product(M_KEYS,B_KEYS))
METHODS=['MEAN','CONVEX','STACK_LR','RESIDUAL_MLP']
assert len(TRIPLES)==18 and len(PAIRS)==21
IDX={k:i for i,k in enumerate(BASE_KEYS)}
FIXED={f'{m}__'+ '__'.join(c):(m,c) for c in TRIPLES+PAIRS for m in METHODS}
# Metadata matched controls for interpreting MRI contribution.
FIXED.update({f'MEAN__{e}__META_ONLY__{b}':('MEAN',(e,'META_ONLY',b)) for e,b in itertools.product(E_KEYS,B_KEYS)})
NESTED=[f'NESTED_TRIMODAL_{m}' for m in METHODS]
ALL_NAMES=BASE_KEYS+list(FIXED)+NESTED
assert len(ALL_NAMES)==175 and len(set(ALL_NAMES))==175
print('FUSION PLAN: 72 trimodal, 84 bimodal, 6 metadata controls, 9 base references, 4 nested selectors',flush=True)

def cols(p,keys):return p[:,[IDX[k] for k in keys]]
def logodds(p):return logit(np.clip(p,.001,.999))

class FusionResidual(nn.Module):
    def __init__(self,d):
        super().__init__();self.skip=nn.Linear(d,1);self.branch=nn.Sequential(nn.Linear(d,4),nn.Tanh(),nn.Dropout(.25),nn.Linear(4,1))
        nn.init.zeros_(self.branch[-1].weight);nn.init.zeros_(self.branch[-1].bias)
    def forward(self,x):return (self.skip(x)+.25*torch.tanh(self.branch(x))).flatten()

def fusion_fit(kind,p,y):
    p=np.asarray(p,float);y=np.asarray(y,int);d=p.shape[1];w=compute_sample_weight('balanced',y)
    if kind=='MEAN':return dict(kind=kind)
    if kind=='CONVEX':
        # Nonnegative simplex with minimum 0.1 per branch; shrink toward equal weights.
        def loss(a):
            q=np.clip(p@a,1e-6,1-1e-6)
            return float(np.average(-y*np.log(q)-(1-y)*np.log1p(-q),weights=w)+.05*np.sum((a-1/d)**2))
        opt=minimize(loss,np.full(d,1/d),method='SLSQP',bounds=[(.1,1.)]*d,constraints=[{'type':'eq','fun':lambda a:a.sum()-1}],options={'maxiter':100,'ftol':1e-10})
        assert opt.success and np.isfinite(opt.x).all() and abs(opt.x.sum()-1)<1e-6,opt.message
        return dict(kind=kind,weights=opt.x)
    sc=StandardScaler().fit(logodds(p));x=sc.transform(logodds(p));x=np.clip(x,-6,6)
    if kind=='STACK_LR':
        m=LogisticRegression(C=.1,class_weight='balanced',solver='liblinear',max_iter=2000).fit(x,y)
        return dict(kind=kind,scaler=sc,model=m)
    assert kind=='RESIDUAL_MLP';states=[]
    # Tiny residual fusion on 2/3 scores, not a raw-signal end-to-end model.
    xx=torch.as_tensor(x,dtype=torch.float32);yy=torch.as_tensor(y,dtype=torch.float32);ww=torch.as_tensor(w,dtype=torch.float32)
    for seed in (SEED,SEED+1,SEED+2):
        torch.manual_seed(seed);m=FusionResidual(d);opt=torch.optim.AdamW(m.parameters(),lr=.003,weight_decay=.15)
        # Warm start with equal linear direction, then learn a small nonlinear correction.
        with torch.no_grad():m.skip.weight.fill_(1/d);m.skip.bias.zero_()
        m.train()
        for _ in range(70):
            opt.zero_grad(set_to_none=True);loss=(nn.functional.binary_cross_entropy_with_logits(m(xx),yy,reduction='none')*ww).mean();assert torch.isfinite(loss)
            loss.backward();nn.utils.clip_grad_norm_(m.parameters(),2.,error_if_nonfinite=True);opt.step()
        states.append({k:v.detach().cpu().numpy().copy() for k,v in m.state_dict().items()})
    return dict(kind=kind,scaler=sc,states=states,dim=d)

def fusion_predict(o,p):
    kind=o['kind']
    if kind=='MEAN':return p.mean(1)
    if kind=='CONVEX':return p@o['weights']
    x=np.clip(o['scaler'].transform(logodds(p)),-6,6)
    if kind=='STACK_LR':return o['model'].predict_proba(x)[:,1]
    pred=[]
    for state in o['states']:
        m=FusionResidual(o['dim']);m.load_state_dict({k:torch.as_tensor(v) for k,v in state.items()});m.eval()
        with torch.inference_mode():pred.append(torch.sigmoid(m(torch.as_tensor(x,dtype=torch.float32))).numpy())
    return np.mean(pred,0)

def fit_fusions(p,y):
    # One predeclared inner-only selection rule: choose triplet by equal-mean AUC.
    # For each fixed recipe the meta-learner fits only on inner cross-fitted base scores.
    # Thresholds are fitted on these training scores (not outer-validation/test labels).
    combo=max(TRIPLES,key=lambda c:roc_auc_score(y,cols(p,c).mean(1)))
    spec={**FIXED,**{f'NESTED_TRIMODAL_{m}':(m,combo) for m in METHODS}}
    objs={};thresholds={k:threshold_from(y,p[:,IDX[k]]) for k in BASE_KEYS}
    for k,(m,c) in spec.items():
        x=cols(p,c);o=fusion_fit(m,x,y);q=fusion_predict(o,x)
        objs[k]=dict(keys=c,fit=o);thresholds[k]=threshold_from(y,q)
    return objs,thresholds,combo

def predict_fusions(p,objs):
    out={k:p[:,i] for i,k in enumerate(BASE_KEYS)}
    out.update({k:fusion_predict(o['fit'],cols(p,o['keys'])) for k,o in objs.items()})
    assert set(out)==set(ALL_NAMES) and all(np.isfinite(v).all() for v in out.values());return out

def make_rows(frame,pred,th,rep,fold):
    return pd.concat([pd.DataFrame(dict(config_id=k,participant_id=frame.participant_id.to_numpy(),target=frame.target.to_numpy(int),score=v,threshold=th[k],margin=v-th[k],repeat=rep,outer_fold=fold)) for k,v in pred.items()],ignore_index=True)

def eval_metrics(y,p,pred):
    tn,fp,fn,tp=confusion_matrix(y,pred,labels=[0,1]).ravel();sens=tp/(tp+fn);spec=tn/(tn+fp)
    return dict(AUC=roc_auc_score(y,p),BA=(sens+spec)/2,ACC=accuracy_score(y,pred),SENS=sens,SPEC=spec,F1=f1_score(y,pred,zero_division=0),MACRO_F1=f1_score(y,pred,average='macro',zero_division=0),MCC=matthews_corrcoef(y,pred),PR_AUC=average_precision_score(y,p),TN=int(tn),FP=int(fp),FN=int(fn),TP=int(tp))

def summarize_fusion(frame):
    rows=[]
    for k,g in frame.groupby('config_id'):
        y=g.target.to_numpy(int);p=g.score.to_numpy(float);r=eval_metrics(y,p,g.margin.to_numpy(float)>=0);r['BA_at_0_5']=balanced_accuracy_score(y,p>=.5);rows.append(dict(config_id=k,**r))
    return pd.DataFrame(rows).sort_values('AUC',ascending=False).reset_index(drop=True)

# ====== Main experiment ======
PDEV=data_pack(D,dev,'DEVELOPMENT');Y=D.target.to_numpy(int)
print('PASS: development features loaded; test feature extraction deferred.',flush=True)
# Every base model is trained once per outer or inner training set and reused
# across the entire combination grid. There is no 18x redundant base training.
outer_rows=[];base_rows=[];ledger=[];t0=time.monotonic()
for fi,(repeat,fold,tr,va) in enumerate(FOLDS,1):
    a=take(PDEV,tr);v=take(PDEV,va);y=Y[tr];inner=np.full((len(tr),len(BASE_KEYS)),np.nan)
    sk=StratifiedKFold(n_splits=3,shuffle=True,random_state=SEED+100*fi)
    for j,(ii,jj) in enumerate(sk.split(np.zeros(len(tr)),y),1):
        seed=SEED+100000+100*fi+j
        obj=base_fit(take(a,ii),(seed,seed+1),(seed+2,seed+3),f'OUTER{fi}_INNER{j}')
        inner[jj]=base_predict(obj,take(a,jj))
        del obj
    assert np.isfinite(inner).all()
    heads,th,combo=fit_fusions(inner,y)
    # Historical EEG/ regional MRI seed formulas preserved for outer fits.
    o=base_fit(a,(SEED+1000*fi+1,SEED+1000*fi),(SEED+10000*fi+1,SEED+10000*fi+91),f'OUTER{fi}')
    q=base_predict(o,v);pred=predict_fusions(q,heads)
    outer_rows.append(make_rows(v['frame'],pred,th,repeat,fold))
    base_rows.append(pd.DataFrame(q,columns=BASE_KEYS).assign(participant_id=v['frame'].participant_id.to_numpy(),target=v['frame'].target.to_numpy(int),repeat=repeat,outer_fold=fold))
    ledger.append(dict(repeat=int(repeat),outer_fold=int(fold),selected_triplet=list(combo),train_ids=a['frame'].participant_id.tolist(),valid_ids=v['frame'].participant_id.tolist(),thresholds=th,convex_weights={k:o['fit']['weights'].tolist() for k,o in heads.items() if o['fit']['kind']=='CONVEX'}))
    print('OUTER',fi,'/6 nested selected',combo,'AUC',round(roc_auc_score(Y[va],pred['NESTED_TRIMODAL_MEAN']),4),'elapsed',round(time.monotonic()-t0,1),flush=True)
    del o,heads,a,v
raw=pd.concat(outer_rows,ignore_index=True);base_raw=pd.concat(base_rows,ignore_index=True)
assert raw.groupby('config_id').size().eq(620).all() and not raw.duplicated(['config_id','participant_id','repeat']).any()
assert set(raw.participant_id)==set(D.participant_id) and not set(raw.participant_id)&(lock|QC13)
raw.to_csv(OUT/'DEV_OUTER_FOLD_PREDICTIONS.csv',index=False);base_raw.to_csv(OUT/'BASE_OUTER_FOLD_SCORES.csv',index=False)
(OUT/'FOLD_TRAINING_LEDGER.json').write_text(json.dumps(ledger,indent=2))
# Primary metric follows original research: average held-out scores over two repeats.
avg=raw.groupby(['config_id','participant_id','target'],as_index=False)[['score','margin','threshold']].mean();avg.to_csv(OUT/'DEV_OOF_MEAN.csv',index=False)
assert avg.groupby('config_id').size().eq(310).all()
dm=summarize_fusion(avg);dm.to_csv(OUT/'DEV_METRICS.csv',index=False)
foldmetrics=pd.concat([summarize_fusion(g).assign(repeat=r,outer_fold=f) for (r,f),g in raw.groupby(['repeat','outer_fold'])],ignore_index=True);foldmetrics.to_csv(OUT/'DEV_FOLD_METRICS.csv',index=False)
print('DEVELOPMENT LEADERS\n',dm.head(25).to_string(index=False),flush=True)
# Final fusion training uses development-only out-of-fold base predictions.
# Average repeat scores to give each participant exactly one row.
final_oof=base_raw.groupby('participant_id')[BASE_KEYS].mean().loc[D.participant_id].to_numpy(float)
heads,th,combo=fit_fusions(final_oof,Y)
final=base_fit(PDEV,(SEED+999999+29,SEED+999999+28),(SEED+999999+1,SEED+999999+91),'FINAL310')
# Serialize all shared base fits and learned fusion heads BEFORE extracting test.
joblib.dump(final,OUT/'BASE_MODELS.joblib',compress=3);joblib.dump(heads,OUT/'FUSION_HEADS.joblib',compress=3)
manifest=dict(primary_rule='nested trimodal selection by inner equal-mean AUC; fixed combinations exploratory, all previously chosen on development',final_triplet=list(combo),thresholds=th,base_recipes=BEHAVIOR_KEYS,meta_cols=META_COLS,configurations={k:dict(method=m,keys=list(c)) for k,(m,c) in FIXED.items()},nested={k:dict(method=heads[k]['fit']['kind'],keys=list(heads[k]['keys'])) for k in NESTED},cohort_hashes={'dev':sha_file(OUT/'STRICT_DEVELOPMENT_310_ROSTER.csv'),'test':sha_file(OUT/'STRICT_TEST_80_ROSTER.csv'),'fold':sha_file(OUT/'FOLDS_USED.csv')},cache_manifest=CACHE_MANIFEST,excluded=sorted(QC13),test='historical repeatedly reused; descriptive only',training_ids=D.participant_id.tolist())
(OUT/'FROZEN_BEFORE_TEST.json').write_text(json.dumps(manifest,indent=2))
print('ALL FINAL FITS FROZEN. Selected triplet',combo,'; extracting retrospective test features now.',flush=True)
# Re-open serialized models to ensure serialization works; test only now.
final=joblib.load(OUT/'BASE_MODELS.joblib');heads=joblib.load(OUT/'FUSION_HEADS.joblib')
test,tqa,tt=raw_extract(T,set(T.participant_id));TRIALS.update(tt);tqa.to_csv(OUT/'RETROSPECTIVE_TEST_QC.csv',index=False)
PTEST=data_pack(T,test,'RETROSPECTIVE_TEST');q=base_predict(final,PTEST);pred=predict_fusions(q,heads)
tp=make_rows(T,pred,th,0,0);assert tp.groupby('config_id').size().eq(80).all();tp.to_csv(OUT/'TEST_PREDICTIONS.csv',index=False)
tm=summarize_fusion(tp);tm.to_csv(OUT/'TEST_METRICS.csv',index=False)
cmp=dm.merge(tm,on='config_id',suffixes=('_dev','_test'),validate='one_to_one');assert len(cmp)==len(ALL_NAMES)
category=lambda k:'BASE' if k in BASE_KEYS else 'NESTED_TRIMODAL' if k in NESTED else 'METADATA_CONTROL' if 'META_ONLY' in k else 'TRIMODAL' if len(FIXED[k][1])==3 else 'BIMODAL'
cmp.insert(1,'category',cmp.config_id.map(category));cmp.to_csv(OUT/'DEV_TEST_COMPARISON.csv',index=False)
show=['config_id','AUC_dev','AUC_test','BA_dev','BA_test','SENS_test','SPEC_test','MCC_test']
for label,g in cmp.groupby('category',sort=False):print('\n'+label+' ALL RESULTS (ranked only by development AUC)\n'+g[show].to_string(index=False),flush=True)
# Additional descriptive checks: within-site AUC and paired uncertainty for
# every fixed and nested model. No model tuning or participant exclusion.
site_rows=[];ci=[];rng=np.random.default_rng(SEED)
for part,frame,pack in [('development',avg,PDEV),('retrospective_test',tp,PTEST)]:
    site_map=dict(zip(pack['frame'].participant_id,pack['site']))
    frame=frame.copy();frame['site']=frame.participant_id.map(site_map).str.split('|',regex=False).str[0]
    for k,g in frame.groupby('config_id'):
        for site,h in g.groupby('site'):
            if h.target.nunique()==2:site_rows.append(dict(partition=part,config_id=k,site=site,n=len(h),ADHD=int(h.target.sum()),NoDX=int((h.target==0).sum()),AUC=roc_auc_score(h.target,h.score)))
        yy=g.target.to_numpy(int);pp=g.score.to_numpy(float);pos=np.flatnonzero(yy==1);neg=np.flatnonzero(yy==0)
        # AUC via pair comparisons; stratified participant bootstrap, descriptive.
        mat=(pp[pos,None]>pp[neg]).astype(float)+.5*(pp[pos,None]==pp[neg]);values=[]
        for _ in range(300):
            i=rng.integers(0,len(pos),len(pos));j=rng.integers(0,len(neg),len(neg));values.append(mat[np.ix_(i,j)].mean())
        ci.append(dict(partition=part,config_id=k,AUC_low=float(np.quantile(values,.025)),AUC_high=float(np.quantile(values,.975))))
pd.DataFrame(site_rows).to_csv(OUT/'SITE_AUC.csv',index=False);pd.DataFrame(ci).to_csv(OUT/'AUC_BOOTSTRAP_DESCRIPTIVE.csv',index=False)
# Per-modality ablation for each trimodal configuration: compare identical
# surviving component(s) and same fusion family, rather than cherry-pick.
look=cmp.set_index('config_id');ab=[]
for c in TRIPLES:
    for m in METHODS:
        full=m+'__'+'__'.join(c)
        for i,k in enumerate(c):
            sub=m+'__'+'__'.join(x for j,x in enumerate(c) if i!=j)
            ab.append(dict(trimodal=full,removed=k,bimodal=sub,delta_AUC_dev=look.loc[full,'AUC_dev']-look.loc[sub,'AUC_dev'],delta_AUC_test=look.loc[full,'AUC_test']-look.loc[sub,'AUC_test']))
pd.DataFrame(ab).to_csv(OUT/'MATCHED_MODALITY_ABLATIONS.csv',index=False)
# Model-free reference: fixed equal combination vs metadata-substituted MRI.
mc=[]
for e,m,b in TRIPLES:
    full=f'MEAN__{e}__{m}__{b}';control=f'MEAN__{e}__META_ONLY__{b}'
    mc.append(dict(trimodal=full,metadata_control=control,delta_AUC_dev=look.loc[full,'AUC_dev']-look.loc[control,'AUC_dev'],delta_AUC_test=look.loc[full,'AUC_test']-look.loc[control,'AUC_test']))
pd.DataFrame(mc).to_csv(OUT/'MRI_METADATA_MATCHED_ABLATION.csv',index=False)
(OUT/'TRAINING_SOURCE.py').write_bytes(RESEARCH_BASE_SOURCE.read_bytes())
zpath=OUT.with_suffix('.zip')
with zipfile.ZipFile(zpath,'w',compression=zipfile.ZIP_DEFLATED) as z:
    for p in OUT.rglob('*'):
        if p.is_file():z.write(p,p.relative_to(OUT))
print('COMPLETE',zpath,flush=True)