"""Chronological tree-model benchmark and validation-set explanations."""
import argparse,json,time
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from src.forecast import FEATURES, features, metrics
from src.forecast_multimodal import WEATHER, make_model
from src.forecast_q1 import TZ
from xgboost import XGBRegressor
from lightgbm import LGBMRegressor

from src.model_input import COLS,input_frame
CONFIGS={
 "hist_gradient_boosting":[dict(max_iter=160,max_leaf_nodes=63,learning_rate=.06),dict(max_iter=260,max_leaf_nodes=127,learning_rate=.06)],
 "xgboost":[dict(n_estimators=300,max_depth=6,learning_rate=.07),dict(n_estimators=420,max_depth=8,learning_rate=.055)],
 "lightgbm":[dict(n_estimators=300,num_leaves=63,learning_rate=.07),dict(n_estimators=450,num_leaves=127,learning_rate=.055)]
}
def make(family,config):
    if family=="hist_gradient_boosting": return make_model(config)
    if family=="xgboost": return XGBRegressor(objective="count:poisson",tree_method="hist",enable_categorical=True,n_jobs=4,random_state=42,**config)
    if family=="lightgbm": return LGBMRegressor(objective="poisson",n_jobs=4,random_state=42,verbosity=-1,deterministic=True,force_col_wise=True,**config)
    raise ValueError(family)
def load(cohort,weather):
    panel=pd.read_csv(cohort,dtype={"station_id":str})
    panel.hour_local=pd.to_datetime(panel.hour_local,utc=True).dt.tz_convert(TZ)
    ids=panel[["station_code","station_id"]].drop_duplicates().sort_values("station_code")
    assert ids.station_code.tolist()==list(range(100)) and len(ids)==100
    df=features(panel).dropna(subset=["actual"])
    wx=pd.read_csv(weather);wx["hour_local"]=pd.to_datetime(wx.pop("time"),utc=True).dt.tz_convert(TZ)
    df=df.merge(wx[["hour_local"]+WEATHER],on="hour_local",how="left",validate="many_to_one")
    if df[COLS+["actual"]].isna().any().any():raise ValueError("Incomplete features")
    return df,ids.station_id.tolist()

def predict(model,x): return np.maximum(model.predict(x),0)

def explain(model,family,val,out):
    # Use validation only, not held-out October/November, for interpretations.
    sample=val.sample(n=min(len(val),6000),random_state=42)
    x=input_frame(sample,family);y=sample.actual
    rng=np.random.default_rng(42); baseline=metrics(y,predict(model,x))["mae"]
    ranking=[]
    for col in COLS:
        scores=[]
        for _ in range(3):
            shuffled=x.copy();shuffled[col]=x[col].iloc[rng.permutation(len(x))].reset_index(drop=True).set_axis(x.index)
            scores.append(metrics(y,predict(model,shuffled))["mae"]-baseline)
        ranking.append({"feature":col,"mae_increase_mean":float(np.mean(scores)),"mae_increase_std":float(np.std(scores))})
    pd.DataFrame(ranking).sort_values("mae_increase_mean",ascending=False).to_csv(out/"permutation_importance.csv",index=False)
    # Model-agnostic permutation SHAP on raw log-count scale. This avoids unsupported
    # categorical tree paths in sklearn's internal histogram representation.
    import shap
    small=sample.sample(n=64,random_state=19);sx=input_frame(small,family)
    bg=input_frame(sample.sample(n=32,random_state=21),family)
    def log_predict(values):
        frame=pd.DataFrame(values,columns=COLS)
        frame["station_code"]=frame.station_code.astype(int)
        return np.log(np.maximum(predict(model,input_frame(frame,family)),1e-15))
    explainer=shap.Explainer(log_predict,bg.astype(float),algorithm="permutation",seed=42)
    sv=explainer(sx.astype(float),max_evals=4*(2*len(COLS)+1),silent=True)
    contrib=np.column_stack([sv.values,sv.base_values]);raw=log_predict(sx.to_numpy())
    err=float(np.max(np.abs(contrib.sum(axis=1)-raw)))
    if err>1e-2:raise ValueError(f"SHAP additivity failed {err}")
    vals=np.asarray(contrib[:,:-1])
    pd.DataFrame({"feature":COLS,"mean_abs_shap_raw":np.abs(vals).mean(axis=0)}).sort_values("mean_abs_shap_raw",ascending=False).to_csv(out/"shap_importance.csv",index=False)
    pred=predict(model,sx)
    local=pd.DataFrame(vals,columns=COLS)
    local.insert(0,"station_id",small.station_id.to_numpy());local.insert(1,"hour_local",small.hour_local.astype(str).to_numpy());local["actual"]=small.actual.to_numpy();local["base_raw"]=contrib[:,-1];local["raw_prediction"]=raw;local["prediction"]=pred
    local.to_csv(out/"shap_examples.csv",index=False)
    return {"permutation_rows":len(sample),"permutation_repeats":3,"validation_sample_mae":baseline,"shap_rows":len(small),"shap_method":"model-agnostic permutation SHAP, 32 background rows, 4 permutations","shap_scale":"raw log-count margin; not departure-unit changes","shap_max_additivity_error":err,"shap_additivity_tolerance":0.01}

def run(cohort,weather,prior,output,resume=False):
    out=Path(output);out.mkdir(parents=True,exist_ok=resume)
    df,ids=load(cohort,weather)
    train=df[df.hour_local<pd.Timestamp("2026-09-01",tz=TZ)]
    val=df[(df.hour_local>=pd.Timestamp("2026-09-01",tz=TZ))&(df.hour_local<pd.Timestamp("2026-10-01",tz=TZ))]
    test=df[df.hour_local>=pd.Timestamp("2026-10-01",tz=TZ)].copy()
    previous=pd.read_csv(Path(prior)/"latest_predictions.csv.gz",dtype={"station_id":str});previous.hour_local=pd.to_datetime(previous.hour_local,utc=True).dt.tz_convert(TZ)
    test=test.merge(previous[["station_id","hour_local","actual","last_hour","frozen_q1","expanded_model"]],on=["station_id","hour_local"],suffixes=("","_prior"),validate="one_to_one")
    assert (len(train),len(val),len(test))==(566300,72000,129500) and np.array_equal(test.actual,test.actual_prior) and np.array_equal(test.lag_1,test.last_hour)
    runs=[];family_choice={};family_models={}
    if resume:
        runs=json.loads((out/"validation_trials.json").read_text())
        assert len(runs)==sum(map(len,CONFIGS.values()))
        for row in runs:
            family=row["family"]
            assert row["config"]==CONFIGS[family][row["candidate"]-1]
            assert row["validation"]["n"]==len(val)
            if family not in family_choice or row["validation"]["mae"]<family_choice[family]["validation"]["mae"]:
                family_choice[family]=row
        selected=min(family_choice,key=lambda f:family_choice[f]["validation"]["mae"])
        cache=out/"validation_winner.joblib"
        if cache.exists(): model=joblib.load(cache)
        else:
            model=make(selected,family_choice[selected]["config"])
            model.fit(input_frame(train,selected),train.actual)
            joblib.dump(model,cache)
        check=metrics(val.actual,predict(model,input_frame(val,selected)))
        assert abs(check["mae"]-family_choice[selected]["validation"]["mae"])<1e-8
        family_models[selected]=model
    else:
        for family,configs in CONFIGS.items():
            tx,vx=input_frame(train,family),input_frame(val,family)
            for i,config in enumerate(configs):
                start=time.monotonic();model=make(family,config);model.fit(tx,train.actual)
                score=metrics(val.actual,predict(model,vx))
                row={"family":family,"candidate":i+1,"config":config,"validation":score,"train_seconds":time.monotonic()-start}
                runs.append(row)
                print("VALIDATION",family,i+1,score,flush=True)
                if family not in family_choice or score["mae"]<family_choice[family]["validation"]["mae"]:
                    family_choice[family]=row;family_models[family]=model
            # Save progress so validation evidence remains available if a later model fails.
            (out/"validation_trials.json").write_text(json.dumps(runs,indent=2))
    winner=min(family_choice,key=lambda f:family_choice[f]["validation"]["mae"])
    (out/"selected_by_validation.json").write_text(json.dumps({"family":winner,"config":family_choice[winner]["config"]},indent=2))
    print("SELECTED",winner,flush=True)
    explanation=explain(family_models[winner],winner,val,out)
    scores={k:metrics(test.actual,test[k]) for k in ["last_hour","frozen_q1","expanded_model"]}
    fit=pd.concat([train,val])
    refit_times={}
    for family,row in family_choice.items():
        start=time.monotonic();model=make(family,row["config"]);model.fit(input_frame(fit,family),fit.actual)
        test[family]=predict(model,input_frame(test,family));scores[family]=metrics(test.actual,test[family]);refit_times[family]=time.monotonic()-start
        print("HOLDOUT",family,scores[family],flush=True)
        if family==winner:joblib.dump({"model":model,"family":family,"station_ids":ids,"feature_names":COLS,"config":row["config"],"input_adapter":"src.forecast_advanced.input_frame"},out/"model.joblib")
    test["month"]=test.hour_local.dt.strftime("%Y-%m");test["hour"]=test.hour_local.dt.hour
    slices=[]
    for key in ["month","hour","weekend","station_id"]:
        for v,g in test.groupby(key):
            slices.append({"slice":key,"value":str(v),**metrics(g.actual,g[winner]),"mean_actual":float(g.actual.mean()),"mean_prediction":float(g[winner].mean())})
    pd.DataFrame(slices).to_csv(out/"error_slices.csv",index=False)
    test[["station_id","hour_local","actual","last_hour","frozen_q1","expanded_model"]+list(CONFIGS)].to_csv(out/"holdout_predictions.csv.gz",index=False,compression="gzip")
    summary={"train_rows":len(train),"validation_rows":len(val),"test_rows":len(test),"refit_rows":len(fit),"station_count":len(ids),"feature_names":COLS,
             "selected_family":winner,"selected_config":family_choice[winner]["config"],"validation_trials":runs,"family_choices":family_choice,"holdout_scores":scores,"refit_seconds":refit_times,"explainability":explanation,
             "protocol":"Jan-Aug train, September validation selection exclusively, Jan-Sep refit, Oct-Nov retrospective holdout. Holdout previously inspected in earlier experiment; not a fresh final external test. Same cohort and rows as prior baseline. Weather 24h forecast, actual prior bike starts. No unseen other stations or later months evaluated."}
    (out/"metrics.json").write_text(json.dumps(summary,indent=2))
    print("COMPLETE",winner,scores[winner],flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--cohort",default="results/2026-extended/cohort_hourly.csv.gz");p.add_argument("--weather",default="data/external/extended/weather.csv");p.add_argument("--prior",default="results/2026-extended");p.add_argument("--output",default="results/2026-advanced");p.add_argument("--resume-validation",action="store_true");a=p.parse_args();run(a.cohort,a.weather,a.prior,a.output,a.resume_validation)
