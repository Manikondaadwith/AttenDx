"""Development-only reproduction. The archive's test members are never opened."""
import argparse
import csv
import hashlib
import io
import json
import re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import sklearn
from scipy.stats import spearmanr
from scipy.spatial import ConvexHull
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import GridSearchCV, KFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import PolynomialFeatures, StandardScaler

FIELDS = {"flanker": ("NIH_Flanker_Computed_Score", "NIH7_Flanker"),
          "card_sort": ("NIH_Card_Sort_Computed_Score", "NIH7_Card")}
ID = re.compile(r"NDAR[A-Z0-9]{8}")


def rows(path, allowed):
    result, duplicate = {}, set()
    with path.open(encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            key = ID.search(row["EID"])
            if key and (name := key.group()) in allowed:
                if name in result:
                    duplicate.add(name)
                result[name] = row
    if duplicate:
        raise ValueError(f"{path.name} contains {len(duplicate)} ambiguous development records")
    return result


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def pipeline():
    return make_pipeline(StandardScaler(), PolynomialFeatures(include_bias=False), StandardScaler(), Ridge())


def reproduce(exports, archive):
    with ZipFile(archive) as z:
        roster = z.read("DEVELOPMENT_ROSTER.csv")
        ids = {r["participant_id"] for r in csv.DictReader(io.StringIO(roster.decode("utf-8-sig")))}
    if len(ids) != 310:
        raise ValueError("Unexpected development roster")
    inputs = [exports / f for f in ("NIH_final.csv", "NIH_Scores.csv", "Basic_Demos.csv", "ACE_SAAT.csv")]
    computed, targets, demos, saat = (rows(path, ids) for path in inputs)
    result = {"version": "hbn-r11-dev310-nih-scale-v1", "sklearn": sklearn.__version__, "inputs": ["assessment_age", "original_computed_score"],
              "development_roster_sha256": hashlib.sha256(roster).hexdigest(),
              "files": {path.name: sha(path) for path in inputs}, "development_participants":len(ids),
              "exports":{}, "saat": {}, "deployment": "research_only"}
    data = []
    age_disagreement, visits = 0, 0
    for key in sorted(ids):
        try:
            c, n = computed[key], targets[key]
            row = [float(c["Age"]), *[float(c[v[0]]) for v in FIELDS.values()], *[float(n[v[1]]) for v in FIELDS.values()]]
        except (KeyError, ValueError):
            continue
        if not np.isfinite(row).all():
            continue
        data.append(row)
        age_disagreement += bool(key in demos and demos[key]["Age"] and abs(float(demos[key]["Age"])-row[0]) > .01)
        visits += c["Days_Baseline"] != n["Days_Baseline"]
    result.update(complete=len(data), incomplete=len(ids)-len(data), ages_differ_from_intake=age_disagreement, baseline_days_differ=visits)
    data = np.asarray(data)
    for index, name in enumerate(FIELDS):
        x, y = data[:,[0,index+1]], data[:,index+3]
        pred = np.empty(len(y))
        winners = []
        for fold,(train,test) in enumerate(KFold(5,shuffle=True,random_state=42).split(x)):
            search = GridSearchCV(pipeline(), {"polynomialfeatures__degree":[1,2,3], "ridge__alpha":[1,10,30]},
                                  scoring="neg_mean_absolute_error", cv=KFold(4,shuffle=True,random_state=100+fold), n_jobs=1)
            search.fit(x[train],y[train])
            pred[test] = search.predict(x[test])
            winners.append(search.best_params_)
        error = abs(y-pred)
        fit = pipeline().set_params(polynomialfeatures__degree=3,ridge__alpha=1.0).fit(x,y)
        a,p,b,r = fit.steps
        output = {"mae":mean_absolute_error(y,pred),"rmse":float(np.sqrt(np.mean(error**2))), "r2":r2_score(y,pred),
                  "spearman":float(spearmanr(y,pred).statistic),"within_five":float(np.mean(error<=5)),
                  "p90":float(np.quantile(error,.9)), "max":float(error.max()),"outer_choices":winners,
                  "min":x.min(axis=0).tolist(),"max_input":x.max(axis=0).tolist(),
                  "mean":a[1].mean_.tolist(),"scale":a[1].scale_.tolist(),"powers":p[1].powers_.tolist(),
                  "poly_mean":b[1].mean_.tolist(),"poly_scale":b[1].scale_.tolist(),
                  "coef":r[1].coef_.tolist(),"intercept":float(r[1].intercept_)}
        grid = np.array([(age, score) for age in np.linspace(x[:,0].min(),x[:,0].max(),60)
                         for score in np.linspace(x[:,1].min(),x[:,1].max(),90)])
        values = fit.predict(grid).reshape(60,90)
        output["domain_equations"] = ConvexHull(x).equations.tolist()
        output.update(grid_decreasing_steps=int(np.sum(np.diff(values,axis=1)<0)),
                      grid_min=float(values.min()),grid_max=float(values.max()))
        result["exports"][name]=output
    for condition in ("Sustained","Impulsive"):
        changes, counts, start = Counter(), Counter(), Counter()
        for record in saat.values():
            keys = [f"_{condition}_trial{k}" for k in range(40)]
            try:
                windows = [float(record["ACE_SAAT_response_window"+k]) for k in keys]
                outcomes = [record["ACE_SAAT_trial_accuracy"+k].lower().replace("_"," ") for k in keys]
                if not np.isfinite(windows).all():
                    continue
            except (KeyError,ValueError):
                continue
            start[windows[0]] += 1
            counts[sum(o in ("hit","miss") for o in outcomes)] += 1
            changes.update(f"{outcomes[i]} {round(windows[i+1]-windows[i],2):g}" for i in range(39))
        result["saat"][condition] = {"initial":dict(start),"targets":dict(counts),"frequent_transitions":changes.most_common(18)}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exports",type=Path)
    parser.add_argument("archive",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    outcome=reproduce(args.exports,args.archive)
    args.output.write_text(json.dumps(outcome,indent=2,allow_nan=False))
    print(json.dumps({k:outcome[k] for k in ("complete","incomplete","ages_differ_from_intake","baseline_days_differ","saat")}))
    for name,item in outcome["exports"].items():
        print(name,{k:item[k] for k in ("mae","rmse","r2","spearman","within_five","p90","max","grid_decreasing_steps","outer_choices")})
