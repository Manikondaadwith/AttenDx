"""Inference methods of the original frozen notebook classes."""
import numpy as np
import torch
from torch import nn

class EEGResidualNet(nn.Module):

    def __init__(self, d):
        super().__init__()
        self.skip = nn.Linear(d, 1)
        self.branch = nn.Sequential(nn.Linear(d, 8), nn.Tanh(), nn.Dropout(0.4), nn.Linear(8, 1))
        nn.init.zeros_(self.branch[-1].weight)
        nn.init.zeros_(self.branch[-1].bias)

    def forward(self, x):
        return (self.skip(x) + 0.25 * torch.tanh(self.branch(x))).flatten()

class Prep:

    def __init__(self, kind):
        self.kind = kind

    def _expand(self, z):
        b = self.imp.transform(z)
        if self.kind.endswith('_FLAGS'):
            b = np.concatenate([b, np.isnan(z).astype(float)], axis=1)
        return b

    def transform(self, X):
        z = self.s0.transform(np.asarray(X, dtype=float))
        b = self.s1.transform(self._expand(z)).astype(np.float32)
        assert b.shape[1] in (37, 74) and np.isfinite(b).all()
        return b

class TorchClassifier:

    def __init__(self, kind, seed):
        self.kind, self.seed = (kind, int(seed))

    def predict_proba(self, X):
        with torch.inference_mode():
            p = torch.sigmoid(self.net(torch.as_tensor(X, dtype=torch.float32))).cpu().numpy()
        return np.column_stack((1 - p, p))

class MRIResidualNet(nn.Module):

    def __init__(self, d):
        super().__init__()
        self.skip = nn.Linear(d, 1)
        self.res = nn.Sequential(nn.Linear(d, 8), nn.Tanh(), nn.Dropout(0.4), nn.Linear(8, 1))
        nn.init.zeros_(self.res[-1].weight)
        nn.init.zeros_(self.res[-1].bias)

    def forward(self, x):
        return (self.skip(x) + 0.25 * torch.tanh(self.res(x))).flatten()

class TrainFoldPrep:

    def __init__(self, mode, img_scale=1.0):
        self.mode = mode
        self.img_scale = float(img_scale)

    def transform(self, X, Z):
        zs = self.zsc.transform(np.asarray(Z, float))
        if self.mode == 'METADATA_ONLY':
            vec = zs
        else:
            a = self.imp.transform(np.asarray(X, float))[:, self.kept]
            if self.ridge is not None:
                a = a - self.ridge.predict(zs)
            a = self.xsc.transform(a) * self.img_scale
            vec = a if self.mode in ('IMAGE_ONLY', 'ADJUSTED_IMAGE') else np.column_stack([a, zs])
        vec = np.asarray(vec, dtype=np.float32)
        assert vec.ndim == 2 and vec.shape[1] == self.dim and np.isfinite(vec).all()
        return vec

class ResidualMRI:

    def __init__(self, seed, epochs=100):
        self.seed = seed
        self.epochs = epochs

    def predict_proba(self, X):
        with torch.inference_mode():
            p = torch.sigmoid(self.net(torch.tensor(X, dtype=torch.float32))).numpy()
        return np.column_stack([1 - p, p])

class FusionResidual(nn.Module):

    def __init__(self, d):
        super().__init__()
        self.skip = nn.Linear(d, 1)
        self.branch = nn.Sequential(nn.Linear(d, 4), nn.Tanh(), nn.Dropout(0.25), nn.Linear(4, 1))
        nn.init.zeros_(self.branch[-1].weight)
        nn.init.zeros_(self.branch[-1].bias)

    def forward(self, x):
        return (self.skip(x) + 0.25 * torch.tanh(self.branch(x))).flatten()
