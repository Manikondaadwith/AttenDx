"""Fitting and scoring the finalized MRI branch for an authorized research fold.

Exact numerical VBM fit/predict primitives from the recovered final fusion base
cell, with explicit input validation and no participant identifiers in source.
"""
from dataclasses import dataclass
import hashlib
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.preprocessing import StandardScaler

META_COLUMNS = (
    "age", "age_squared", "sex_male",
    "SITE_HBNsiteCBIC|VNavNorm", "SITE_HBNsiteRU|HCP", "log_tiv",
)
GRID = (113, 137, 113)
VOXELS = 224181
N_SELECTED = 256
DEV_SHA = "7c02035e70b3a277a635940e0cfa9786bddfd70e9b68d031370c99d691fe6255"
HIST_SHA = "177ff5eed55de1f4ce4705d33e052f2a2fa8c3d79e17eb815c7e357ea34a9ba9"
EXCLUDED_SHA = "7645c01620dc26deae0d09e2c0c6e8a8a17a057f490fbb78e8a2932951b59bc4"
LOCK_SHA = "988ebe210554e1645872f626487fab17a1b271f2929d6301f3cd14a8220215f2"


def _require(test, detail):
    if not test:
        raise ValueError(detail)


def _ids(values):
    import re
    regex = re.compile(r"NDAR[A-Z0-9]{8}(?![A-Z0-9])", re.I)
    ids = []
    for v in values:
        match = {m.group(0).upper() for m in regex.finditer(str(v))}
        _require(len(match) == 1, "Expected one official HBN identifier per row")
        ids.append(next(iter(match)))
    _require(len(ids) == len(set(ids)), "Duplicate participant rows")
    return ids


def _private_path(path):
    p = Path(path).resolve(strict=True)
    _require(not p.is_relative_to(Path(__file__).resolve().parents[2]),
             "Restricted records must remain outside the checkout")
    return p


@dataclass(frozen=True)
class FrozenSplit:
    development: frozenset
    historical: frozenset
    excluded: frozenset
    locked: frozenset
    targets: dict

    @classmethod
    def from_files(cls, development_csv, historical_csv, locked_ids_txt, excluded_ids_txt):
        """Read external authorized manifests, preserving exact sorted roster hashes."""
        import pandas as pd

        def roster(path, count, counts, sha):
            frame = pd.read_csv(_private_path(path), dtype={"participant_id": str})
            _require(set(frame.columns) >= {"participant_id", "target"}, "Roster columns missing")
            frame = frame[["participant_id", "target"]].copy()
            frame["participant_id"] = _ids(frame.participant_id)
            frame = frame.sort_values("participant_id").reset_index(drop=True)
            _require(len(frame) == count and frame.target.value_counts().to_dict() == counts,
                     "Roster class counts do not match the frozen partition")
            _require(hashlib.sha256(frame.to_csv(index=False).encode()).hexdigest() == sha,
                     "Roster fingerprint does not match the archived partition")
            return dict(zip(frame.participant_id,frame.target))

        dev = roster(development_csv, 310, {1: 266, 0: 44}, DEV_SHA)
        hist = roster(historical_csv, 80, {1: 69, 0: 11}, HIST_SHA)
        locked = frozenset(_ids(_private_path(locked_ids_txt).read_text().splitlines()))
        excluded = frozenset(_ids(_private_path(excluded_ids_txt).read_text().splitlines()))
        _require(len(locked) == 109 and hashlib.sha256("\n".join(sorted(locked)).encode()).hexdigest() == LOCK_SHA,
                 "Locked partition fingerprint does not match")
        _require(len(excluded) == 13 and hashlib.sha256("\n".join(sorted(excluded)).encode()).hexdigest() == EXCLUDED_SHA,
                 "Excluded development fingerprint does not match")
        _require(not (excluded & (dev.keys() | locked))
                 and not (dev.keys() & locked) and hist.keys() <= locked,
                 "Frozen cohort boundaries do not match")
        return cls(frozenset(dev),frozenset(hist),excluded,locked,{**dev,**hist})

    def validate_training(self, participant_ids, labels):
        ids = _ids(participant_ids)
        y = np.asarray(labels)
        _require(len(ids) == len(y) and set(ids) <= self.development
                 and not (set(ids) & (self.excluded | self.locked)),
                 "Only archived development participants can fit a member")
        _require(np.array_equal(y,np.asarray([self.targets[i] for i in ids])),
                 "Labels do not match the archived roster")
        return frozenset(ids)


def load_s8(smoothed_gray_matter_paths, reference_path):
    """Read existing authorized s8mwp1 images using the archived grid and stride."""
    import nibabel as nib
    ref_img = nib.load(str(_private_path(reference_path)))
    _require(ref_img.shape == GRID,"Reference does not match the archived MRI grid")
    vectors=[]
    for path in smoothed_gray_matter_paths:
        img=nib.load(str(_private_path(path)))
        _require(img.shape == ref_img.shape and np.allclose(img.affine,ref_img.affine,atol=1e-4,rtol=0),
                 "MRI map geometry mismatch")
        a=img.get_fdata(dtype=np.float32,caching="unchanged")
        _require(np.isfinite(a).all() and a.min() >= -1e-5 and a.sum() > 0,"Invalid gray matter map")
        vectors.append(np.maximum(a[::2,::2,::2],0).ravel())
    return np.stack(vectors)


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


def _fit_member_numeric(X, Z, y):
    # Exact finalist selection: original float64 metadata LR + adjusted, joint VBM.
    vs=StandardScaler().fit(Z)
    vm=LogisticRegression(C=.03,solver="liblinear",class_weight="balanced",max_iter=4000).fit(vs.transform(Z),y)
    vb=vbm_fit(X,Z,y,True,True,N_SELECTED)
    return {"vs":vs,"vm":vm,"vb":vb}


def _arrays(X, Z, n):
    X, Z = np.asarray(X), np.asarray(Z, dtype=float)
    _require(X.shape == (n,VOXELS) and Z.shape == (n,len(META_COLUMNS))
             and np.isfinite(X).all() and np.isfinite(Z).all(),"Invalid MRI fold inputs")
    return X,Z


def fit_mri_member(X, Z, y, *, participant_ids, split):
    """Fit only the authorized development fold. Returned metadata is private."""
    y=np.asarray(y)
    ids=split.validate_training(participant_ids,y)
    X,Z=_arrays(X,Z,len(ids))
    _require(y.ndim == 1 and set(y) == {0,1} and min(np.bincount(y)) >= 2,"Both classes require at least two training examples")
    return {**_fit_member_numeric(X,Z,y),"training_ids":ids}


def predict_mri_member(member, X, Z, *, participant_ids, split):
    """Score held-out development or retrospective historical cases, never re-fit."""
    ids=_ids(participant_ids)
    _require(set(ids) <= (split.development | split.historical)
             and not set(ids) & member["training_ids"],"Prediction must use a held-out archived partition")
    X,Z=_arrays(X,Z,len(ids))
    vmeta=member["vm"].predict_proba(member["vs"].transform(Z))[:,1]
    return .75*vmeta+.25*vbm_predict(member["vb"],X,Z)
