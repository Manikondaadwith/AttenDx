"""Replay original HBN behavioral measurements locally. Print only aggregate errors."""
import sys
import zipfile
from pathlib import Path
import pandas as pd
import numpy as np
from .branches import CONTRACT, behavior_probability
from .model import load_model


def verify(reference):
    with zipfile.ZipFile(reference / "HBN_FRESH_FROZEN_PILOT_REPORTS.zip") as archive:
        people = pd.read_csv(archive.open("FROZEN_PILOT_ROSTER.csv"),usecols=["participant_id","age"])
        expected = pd.read_csv(archive.open("FRESH_BEHAVIOR_ONLY_PREDICTIONS.csv"),
                               usecols=["participant_id","model","score"]).pivot(index="participant_id",columns="model",values="score")
    def indexed(path,cols):
        table = pd.read_csv(path,usecols=cols,low_memory=False)
        table.index=table.EID.str.extract(r"(NDAR[A-Z0-9]{8})",expand=False)
        return table.loc[table.index.isin(expected.index)]
    saat=indexed(next(reference.rglob("ACE_SAAT.csv")),lambda c:c=="EID" or c.startswith(("ACE_SAAT_response_time_","ACE_SAAT_trial_accuracy_")))
    nih=indexed(reference/"NIH_Scores_R11.csv",["EID",*CONTRACT["behavior_nih"]])
    members=load_model()["ensemble"]["members"]
    errors=[]
    for row in people.itertuples():
        if row.participant_id not in expected.index: continue
        trial=saat.loc[row.participant_id]
        record=dict(age=row.age,protocol="HBN_ACE_SAAT",rt_representation="original_HBN_source")
        for key in CONTRACT["behavior_nih"]:
            record[key]=float(nih.loc[row.participant_id,key])
        for cond in ("sustained","impulsive"):
            record[cond]=[]
            for i in range(40):
                suffix=f"_{cond.title()}_trial{i}"
                outcome=str(trial["ACE_SAAT_trial_accuracy"+suffix]).strip().lower().replace("_"," ").replace("-"," ")
                rt=pd.to_numeric(trial["ACE_SAAT_response_time"+suffix],errors="coerce")
                record[cond].append(dict(outcome=outcome,rt=rt))
        scores={key:np.mean([behavior_probability(record,m["beh"][recipe]) for m in members])
                for key,recipe in CONTRACT["behavior_recipes"].items()}
        errors.append([abs(score-expected.loc[row.participant_id,key]) for key,score in scores.items()])
    assert len(errors)==len(people) and len(errors)>0
    print("Behavioral cases:",len(errors),"maximum BEH_E/F errors:",np.max(errors,axis=0))
    np.testing.assert_allclose(errors,0.,atol=2e-13,rtol=0)


if __name__=="__main__":
    verify(Path(sys.argv[1]))
