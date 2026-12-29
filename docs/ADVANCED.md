# Advanced ML: model selection and explainability

## Experiment design
The original 2026 station cohort consists of 100 stations, selected using only Jan–Feb. Rebuild the exact same 16 features using existing lagged bike observations, calendar encodings and archived 24-hour-ahead weather forecasts. January–August is training; September is validation; October–November is a retrospective comparison holdout. All models have exactly identical scored rows. Selection uses September MAE only; the prior Q1 and prior expanded model predictions are joined by station and timestamp and reconciled against actuals. Refit each family finalist using Jan–Sep and compare on Oct–Nov. This holdout was already examined in the previous experiment, so it is not a fresh external test and cannot substantiate prospective performance; a later untouched month is needed.

The benchmark compares histogram gradient boosting (scikit-learn), XGBoost, and LightGBM, all using a Poisson count objective, native categorical station identity, fixed seed 42, CPU training and two predefined parameter configurations per family. This is a bounded grid search, not exhaustive optimization; preserve the validation evidence even when a subsequent explanation run fails.

## Interpretability
- Permutation importance: sample 6,000 September validation rows; shuffle one feature at a time, repeat three times, and measure the change in prediction MAE. Correlations and physically implausible shuffled combinations limit interpretation.
- Approximate permutation SHAP: explain 64 September validation rows against 32 background validation rows, using model-agnostic permutation approximation on the log-count prediction scale. This avoids the categorical-tree path issue encountered in the first exact TreeSHAP attempt. The additivity check allows a 0.01 raw-log tolerance (approximately 1% multiplicative discrepancy), and reports the measured maximum discrepancy. SHAP is not a causal analysis; contributions are not units of departures.
- The explanations describe the selected Jan–Aug validation model, not the subsequent Jan–Sep refit. Use them as a diagnostic, not as exact attributions for the deployment artifact.
- Held-out error slices by month, local hour, weekend and station, with actual and predicted means, MAE, RMSE and WAPE.

## Reproduce
From the project root:
```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m src.forecast_advanced --output results/reproduced-advanced
python -m src.dashboard_advanced --results results/reproduced-advanced --output dashboard/reproduced-advanced.html
```
The cohort, weather forecasts and prior model predictions are already in the bundle; raw trip archives are excluded. The optional `--resume-validation` resumes a previous completed grid search from its validated results. Do not use to skip validation on different data.

Outputs: `metrics.json`, `validation_trials.json`, `selected_by_validation.json`, `holdout_predictions.csv.gz`, `permutation_importance.csv`, `shap_importance.csv`, `shap_examples.csv`, `error_slices.csv`, and selected final model `model.joblib` under `results/2026-advanced`. Only load trusted model artifacts. Model input adapter preserves native categorical encoding. The original dashboard and previous models remain available.

## Executed results

| Model | September validation MAE | Oct–Nov MAE | RMSE | WAPE |
|---|---:|---:|---:|---:|
| last_hour | — | 4.836 | 8.105 | 43.96% |
| frozen_q1 | — | 3.326 | 5.386 | 30.23% |
| expanded_model | — | 3.044 | 4.817 | 27.67% |
| hist_gradient_boosting | 3.372 | 2.988 | 4.743 | 27.16% |
| xgboost | 3.468 | 3.052 | 4.811 | 27.74% |
| lightgbm | 3.379 | 2.991 | 4.738 | 27.19% |

Validation selected **hist_gradient_boosting**, configuration {'max_iter': 260, 'max_leaf_nodes': 127, 'learning_rate': 0.06}. Test MAE improves by 38.21% vs prior-hour baseline and 1.83% vs earlier expanded model. LightGBM has marginally lower test RMSE but selection was locked to validation MAE. All scores use the same 129,500 held-out rows.

SHAP maximum log-scale additivity discrepancy: 0.003794, less than the 0.01 tolerance. Ten automated tests pass. The HTML dashboard JS/DOM smoke tests pass; browser visual verification remains unavailable.
