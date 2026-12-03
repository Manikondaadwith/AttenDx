"""Source-derived EEG branch fitted within an authorized fold. No execution on import."""

from __future__ import annotations

import numpy as np
import pandas as pd
import torch
from sklearn.impute import KNNImputer, SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.utils.class_weight import compute_sample_weight
from torch import nn

FEATURES=[f'EC_{r}_{band}_{unit}' for r in ('frontal','central','temporal','parietal') for band in ('delta','theta','alpha','beta') for unit in ('log10_uV2','relative')]+['posterior_EC_alpha_log10_uV2','posterior_EC_IAF_hz','posterior_EC_IAF_peak_height','posterior_EC_aperiodic_exponent','posterior_EC_aperiodic_offset']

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


def fit_eeg_branches(features, target, *, residual_seed, logistic_seed):
    """Pass only training-fold rows in archived feature order; keep membership private."""
    features = np.asarray(features, dtype=float)
    target = np.asarray(target)
    if features.ndim != 2 or features.shape[1] != len(FEATURES) or target.shape != (len(features),):
        raise ValueError("expected a matching target vector and training matrix with 37 features")
    if set(target) != {0, 1}:
        raise ValueError("expected both binary classes in training fold")
    # Original base_fit EEG block; seed_eeg[0] and [1] were provided by the fold orchestrator.
    w = compute_sample_weight("balanced", target)
    preprocessor = Prep("MEDIAN_FLAGS").fit(features)
    values = preprocessor.transform(features)
    residual = TorchClassifier("RESIDUAL_NN", residual_seed).fit(values, target, sample_weight=w)
    logistic = LogisticRegression(C=.3, solver="liblinear", max_iter=3000, random_state=logistic_seed).fit(
        values, target, sample_weight=w
    )
    return preprocessor, residual, logistic


def features_in_order(frame):
    """Mirror original load_eeg numeric conversion and IAF masking on prejoined rows."""
    values = frame[FEATURES].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan)
    flags = frame.posterior_EC_IAF_fit_ok.astype(str).str.strip().str.lower().isin(("true", "1", "yes", "1.0"))
    values.loc[~flags, ["posterior_EC_IAF_hz", "posterior_EC_IAF_peak_height"]] = np.nan
    return values.to_numpy(float)
