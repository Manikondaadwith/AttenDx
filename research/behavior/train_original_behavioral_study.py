# HBN advanced behavioral-only study. Strict 310/80. No diagnostic or imaging predictors.
# Historical 80-person test is reused and exploratory. Never choose recipes on test.
import argparse
import csv
import hashlib
import os
import re
from pathlib import Path

def read_frozen_qc_ids(path):
    with path.open(encoding='utf-8-sig', newline='') as source:
        rows = csv.DictReader(source)
        if rows.fieldnames is None or 'participant_id' not in rows.fieldnames:
            raise ValueError('EEG QC manifest must have a participant_id column.')
        values = [(row.get('participant_id') or '').strip().upper() for row in rows]
    if len(values) != 13 or len(set(values)) != 13 or not all(
        re.fullmatch(r'NDAR[A-Z0-9]{8}', item) for item in values
    ):
        raise ValueError('Expected 13 distinct participant IDs in the private EEG QC manifest.')
    ids = set(values)
    digest = hashlib.sha256('\n'.join(sorted(ids)).encode()).hexdigest()
    if digest != '7645c01620dc26deae0d09e2c0c6e8a8a17a057f490fbb78e8a2932951b59bc4':
        raise ValueError('EEG QC manifest differs from the frozen exclusion set.')
    return ids

parser = argparse.ArgumentParser(description='Replay the original strict-cohort behavioral source study with authorized inputs only. Generated outputs are restricted.')
parser.add_argument('--input-root', required=True, type=Path, help='Private authorized input tree with the original dataset layout.')
parser.add_argument('--output-root', required=True, type=Path, help='Private output root outside the repository; outputs may contain participant information.')
parser.add_argument('--eeg-qc-manifest', required=True, type=Path, help='Private CSV containing the exact 13 frozen EEG QC exclusions.')
args = parser.parse_args()
repository_root = Path(__file__).resolve().parents[2]
output_root = args.output_root.resolve()
if output_root.is_relative_to(repository_root):
    parser.error('Output root must resolve outside the repository because study outputs are restricted.')
if not args.input_root.is_dir():
    parser.error('Input root must be an existing directory.')
try:
    QC13 = read_frozen_qc_ids(args.eeg_qc_manifest)
except (OSError, ValueError) as exc:
    parser.error(str(exc))
for var in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[var]='1'
from datetime import datetime, timezone
import time, json, zipfile, warnings, platform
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
ROOT = args.input_root.resolve()
OUT = output_root / ('HBN_BEHAVIOR_STRICT310_FINAL_' + datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S'))
OUT.mkdir(parents=True, exist_ok=True)
START = time.monotonic()
# These are independent EEG regional-coverage flags, NOT proven MRI QC failures.
assert len(QC13)==13
ID_RE = re.compile(r'NDAR[A-Z0-9]{8}(?![A-Z0-9])',re.I)
def pid(x):
    v={m.group(0).upper() for m in ID_RE.finditer(str(x))}
    return next(iter(v)) if len(v)==1 else None
def sha_file(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda:f.read(1<<20),b''): h.update(b)
    return h.hexdigest()
def find_one(name, include=None):
    v=[p for p in ROOT.rglob(name) if include is None or include in str(p).lower()]
    assert len(v)==1, f'Expected exactly one {name} [{include}], got {v[:10]}. Check attached datasets.'
    return v[0]
def truthful(s):
    return s.astype(str).str.strip().str.lower().isin(['true','1','1.0','yes'])

eeg_path=find_one('participant_features.csv','hbn-adhd-eeg-preprocessed-v2')
split_path=find_one('FROZEN_544_DEV_TEST_SPLIT.csv')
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

fold_files=list(ROOT.rglob('FUSION_OUTER_FOLDS.csv')) + list(output_root.rglob('FUSION_OUTER_FOLDS.csv'))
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

SAAT=find_one('ACE_SAAT.csv')
NIH=find_one('NIH_Scores_R11.csv')
AGE=find_one('study-HBN_desc-participants.tsv','hbn-adhd-multimodal-working')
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

IMP='STRICT_EXPERT_IMP';EXEC='STRICT_EXPERT_NIH_EXEC';SUST='STRICT_EXPERT_SUST';MEM='STRICT_EXPERT_NIH_MEMORY'
expert_keys=[SUST,IMP,EXEC]+([MEM] if MEM in CATALOG else [])
# Predefined equal/weighted pools. The 70.98% pair was discovered on these
# development folds previously; label its score exploratory even when reproduced.
BLENDS={'FIXED_A_B_BLEND':{'BEHAVIOR_A':.5,'BEHAVIOR_B':.5},
        'V3_EXPERT_MEAN':{k:1/len(expert_keys) for k in expert_keys},
        'V4_TWO_EXPERT_50_50':{IMP:.5,EXEC:.5},
        'V4_TWO_EXPERT_65_35':{IMP:.65,EXEC:.35},
        'V4_TWO_EXPERT_35_65':{IMP:.35,EXEC:.65},
        'V4_THREE_EXPERT':{IMP:1/3,EXEC:1/3,SUST:1/3},
        'V4_PAIR_PSY_LR':{IMP:.25,EXEC:.25,'STRICT_PSY_NIH2_norm_LR':.5},
        'V4_PAIR_BEHAVIOR_C':{IMP:.25,EXEC:.25,'BEHAVIOR_C':.5},
        'V4_COMPACT_STAT_BLEND':{'STRICT_PSY_NIH2_norm_LR':1/3,'STRICT_PSY_NIH2_norm_ELASTIC':1/3,'FOCUS_IMP_NIH2_norm_LR':1/3}}
if 'EXT_EXPERT_IMP' in CATALOG or 'EXT_EXPERT_NIH_EXEC' in CATALOG:
    BLENDS['V4_EXTENDED_PAIR']={('EXT_EXPERT_IMP' if 'EXT_EXPERT_IMP' in CATALOG else IMP):.5,('EXT_EXPERT_NIH_EXEC' if 'EXT_EXPERT_NIH_EXEC' in CATALOG else EXEC):.5}
assert all(set(b)<=set(CATALOG)|set(REFS) and abs(sum(b.values())-1)<1e-9 for b in BLENDS.values())
def fixed_pools(p):
    out={k:sum(w*p[j] for j,w in b.items()) for k,b in BLENDS.items()}
    q=np.column_stack([p[k] for k in expert_keys]);out['V3_EXPERT_MAX']=q.max(1);out['V3_EXPERT_TOP2']=np.sort(q,axis=1)[:,-2:].mean(1)
    return out

def stack_features(p,keys):return logit(np.clip(np.column_stack([p[k] for k in keys]),.001,.999))
def inner_select(tr,seed):
    y=tr.target.to_numpy(int);cv=list(StratifiedKFold(3,shuffle=True,random_state=seed).split(tr,y));pp={};folds=[]
    for it,iv in cv:
        p,_=fit_batch(tr.iloc[it],tr.iloc[iv]);p.update(fixed_pools(p));folds.append(iv)
        for k,v in p.items():
            if k not in pp:pp[k]=np.full(len(tr),np.nan)
            pp[k][iv]=v
    assert all(np.isfinite(v).all() for v in pp.values())
    # AUC averaged across inner validation folds prevents fold-specific score shifts
    # from driving selection. Thresholds learned only on inner OOF predictions.
    scores={k:float(np.mean([roc_auc_score(y[i],v[i]) for i in folds])) for k,v in pp.items()}
    best=max(scores,key=lambda k:(scores[k],k));best_lr=max((k for k,r in CATALOG.items() if r['kind'] in ('LR','LR003','LR03','RANK_LR')),key=lambda k:(scores[k],k))
    pair_names=[k for k in BLENDS if k.startswith('V4_TWO_EXPERT') or k=='V4_EXTENDED_PAIR'];pair_best=max(pair_names,key=lambda k:(scores[k],k))
    stacks={};stack_keys={'V3_EXPERT_STACK':expert_keys,'V4_PAIR_STACK':[IMP,EXEC],'V4_THREE_STACK':[IMP,EXEC,SUST]}
    for k,keys in stack_keys.items():
        x=stack_features(pp,keys);stack=LogisticRegression(C=.03,class_weight='balanced',solver='liblinear').fit(x,y);stacks[k]=dict(keys=keys,model=stack)
        # Threshold from cross-fitted second-level predictions. This is a training
        # calibration heuristic, not an independently scored stack selection.
        z=np.empty(len(y))
        for it,iv in cv:
            m=LogisticRegression(C=.03,class_weight='balanced',solver='liblinear').fit(x[it],y[it]);z[iv]=m.predict_proba(x[iv])[:,1]
        pp[k]=z
    pp.update(NESTED_BEST=pp[best],NESTED_LR=pp[best_lr],NESTED_PAIR=pp[pair_best])
    return dict(best=best,best_lr=best_lr,pair_best=pair_best,scores=scores,stacks=stacks,thresholds={k:threshold_from(y,v) for k,v in pp.items()})

def complete_predictions(p,s):
    p=dict(p);p.update(fixed_pools(p))
    for k,o in s['stacks'].items():p[k]=o['model'].predict_proba(stack_features(p,o['keys']))[:,1]
    p.update(NESTED_BEST=p[s['best']],NESTED_LR=p[s['best_lr']],NESTED_PAIR=p[s['pair_best']])
    assert set(p)==set(s['thresholds'])
    return p

def rec_frame(data,key,p,t,rep,fold):
    d=data[['participant_id','target']].copy();d['config_id']=key;d['score']=p;d['threshold']=t;d['margin']=p-t;d['repeat']=rep;d['outer_fold']=fold;return d

def run_development():
    rows=[];foldmetrics=[];choices=[]
    for i,(rep,fold,it,iv) in enumerate(FOLDS,1):
        tr,va=dev.iloc[it],dev.iloc[iv];s=inner_select(tr,SEED+i);p,_=fit_batch(tr,va);p=complete_predictions(p,s)
        for k,v in p.items():
            t=s['thresholds'][k];rows.append(rec_frame(va,k,v,t,rep,fold));foldmetrics.append(dict(config_id=k,repeat=rep,outer_fold=fold,**met(va.target.to_numpy(int),v,t)))
        choices.append(dict(repeat=rep,outer_fold=fold,best=s['best'],best_lr=s['best_lr'],pair_best=s['pair_best'],scores=json.dumps(s['scores']),thresholds=json.dumps(s['thresholds'])))
        print('OUTER',i,'/6','best',s['best'],'pair',s['pair_best'],'pair AUC',round(roc_auc_score(va.target,p['V4_TWO_EXPERT_50_50']),4),'elapsed',round(time.monotonic()-START,1),flush=True)
        pd.concat(rows,ignore_index=True).to_csv(OUT/'DEV_OUTER_FOLD_PREDICTIONS_PARTIAL.csv',index=False)
        pd.DataFrame(choices).to_csv(OUT/'NESTED_CHOICES.csv',index=False)
    oof=pd.concat(rows,ignore_index=True);assert oof.groupby('config_id').size().eq(620).all();assert not oof.duplicated(['config_id','repeat','participant_id']).any()
    oof.to_csv(OUT/'DEV_OUTER_FOLD_PREDICTIONS.csv',index=False);(OUT/'DEV_OUTER_FOLD_PREDICTIONS_PARTIAL.csv').unlink(missing_ok=True)
    pd.DataFrame(foldmetrics).to_csv(OUT/'DEV_FOLD_METRICS.csv',index=False)
    avg=oof.groupby(['config_id','participant_id','target'],as_index=False).agg(score=('score','mean'),margin=('margin','mean'));assert avg.groupby('config_id').size().eq(310).all()
    avg.to_csv(OUT/'DEV_OOF_MEAN.csv',index=False);res=[]
    for k,g in avg.groupby('config_id'):
        y=g.target.to_numpy(int);p=g.score.to_numpy();m=met(y,(g.margin.to_numpy()>=0).astype(float));m.update(AUC=roc_auc_score(y,p),PR_AUC=average_precision_score(y,p),BA_at_0_5=met(y,p)['BA']);q=oof[oof.config_id.eq(k)].pivot(index='participant_id',columns='repeat',values='score');res.append(dict(config_id=k,**m,rank_stability=float(spearmanr(q.iloc[:,0],q.iloc[:,1]).statistic)))
    dm=pd.DataFrame(res).sort_values('AUC',ascending=False);dm.to_csv(OUT/'DEV_METRICS.csv',index=False)
    print('ALL DEVELOPMENT RESULTS (fixed recipes exploratory; nested procedures separately labeled)\n',dm[['config_id','AUC','BA','SENS','SPEC','rank_stability']].to_string(index=False),flush=True)
    return dm,avg

# All full fits, thresholds, stacking weights and selection frozen before test access.
def freeze_final():
    s=inner_select(dev,SEED+100);_,objs=fit_batch(dev)
    (OUT/'CHECKPOINTS').mkdir(exist_ok=True)
    for k,m in objs.items():joblib.dump(m,OUT/'CHECKPOINTS'/f'{k}.joblib',compress=3)
    joblib.dump(s,OUT/'CHECKPOINTS'/'FINAL_SELECTION_AND_STACKS.joblib',compress=3)
    manifest=dict(base_recipes=CATALOG,blocks=BLOCKS,fixed_blends=BLENDS,expert_keys=expert_keys,selection={k:v for k,v in s.items() if k!='stacks'},stacks={k:dict(keys=v['keys'],coef=v['model'].coef_.tolist(),intercept=v['model'].intercept_.tolist()) for k,v in s['stacks'].items()},references=REFS,retrospective_test=EVALUATE_RETROSPECTIVE_TEST,selection_rule='development inner-fold AUC only; fixed recipes exploratory')
    (OUT/'FROZEN_BEFORE_TEST.json').write_text(json.dumps(manifest,indent=2));print('FINAL FITS FROZEN',len(objs),'base models;',len(s['thresholds']),'total evaluations. Nested winners',s['best'],s['best_lr'],s['pair_best'],flush=True)
    return s,objs

def evaluate_retrospective(s,objs,dm):
    test,tqa,tt=raw_extract(T,set(T.participant_id));TRIALS.update(tt);assert test.participant_id.tolist()==T.participant_id.tolist();tqa.to_csv(OUT/'RETROSPECTIVE_TEST_QC.csv',index=False)
    p=complete_predictions(predict_batch(objs,test),s);rows=[];tm=[]
    for k,v in p.items():
        t=s['thresholds'][k];rows.append(rec_frame(test,k,v,t,0,0));tm.append(dict(config_id=k,**met(test.target.to_numpy(int),v,t),BA_at_0_5=met(test.target.to_numpy(int),v)['BA'],threshold=t))
    tpred=pd.concat(rows,ignore_index=True);assert tpred.groupby('config_id').size().eq(80).all();tpred.to_csv(OUT/'TEST_PREDICTIONS.csv',index=False)
    tm=pd.DataFrame(tm);tm.to_csv(OUT/'TEST_METRICS.csv',index=False);cmp=dm.merge(tm,on='config_id',suffixes=('_dev','_test'),validate='one_to_one');assert len(cmp)==len(dm)==len(tm)
    cmp.to_csv(OUT/'DEV_TEST_COMPARISON.csv',index=False)
    print('ALL FINAL COMPARISONS (historical test is exploratory; ranked ONLY by development AUC)\n',cmp[['config_id','AUC_dev','AUC_test','BA_dev','BA_test','SENS_test','SPEC_test','BA_at_0_5_test']].to_string(index=False),flush=True)
    return cmp

# Runtime entry point; everything above can be reused for inference.
DM,AVG=run_development()
SEL,FINAL=freeze_final()
CMP=evaluate_retrospective(SEL,FINAL,DM) if EVALUATE_RETROSPECTIVE_TEST else None
# Uncertainty for every fixed recipe; descriptive, not independent confirmation.
rng=np.random.default_rng(SEED);ci=[];frames=[('dev',AVG)]
if EVALUATE_RETROSPECTIVE_TEST:frames.append(('retrospective_test',pd.read_csv(OUT/'TEST_PREDICTIONS.csv')))
for part,frame in frames:
    for k,g in frame.groupby('config_id'):
        y=g.target.to_numpy(int);p=g.score.to_numpy(float);pos=np.flatnonzero(y==1);neg=np.flatnonzero(y==0);vals=[]
        for _ in range(200):
            ix=np.r_[rng.choice(pos,len(pos),replace=True),rng.choice(neg,len(neg),replace=True)];vals.append(roc_auc_score(y[ix],p[ix]))
        ci.append(dict(partition=part,config_id=k,AUC_low=float(np.quantile(vals,.025)),AUC_high=float(np.quantile(vals,.975))))
pd.DataFrame(ci).to_csv(OUT/'AUC_BOOTSTRAP_DESCRIPTIVE.csv',index=False)
(OUT/'PROVENANCE.json').write_text(json.dumps(dict(strict_dev=310,strict_test=80,excluded=sorted(QC13),locked_ids=109,extra_task_coverage=coverage[['saat_age','nih_exec','nih_memory','both']].sum().to_dict(),inputs={str(p):sha_file(p) for p in [SAAT,NIH,AGE,eeg_path,split_path,fold_path]+manifest_paths+[s['path'] for s in TASK_SPECS]},fold_hash=sha_file(OUT/'FOLDS_USED.csv'),tabpfn=TABPFN is not None,catboost=CatBoostClassifier is not None,scoring='literal categorical outcomes; dictionary unverified; no guessed timing units or chronological features',historical_test_used=EVALUATE_RETROSPECTIVE_TEST,n_configurations=len(DM),primary_selection='development only, no test feedback into fit'),indent=2))
# The repository is the source of record; do not copy notebook history into outputs.
zip_path=OUT.with_suffix('.zip')
with zipfile.ZipFile(zip_path,'w',compression=zipfile.ZIP_DEFLATED) as z:
    for p in sorted(OUT.rglob('*')):
        if p.is_file():z.write(p,p.relative_to(OUT))
print('COMPLETE:',zip_path,flush=True)
