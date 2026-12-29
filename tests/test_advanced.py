import unittest
import numpy as np
import pandas as pd
from src.forecast_advanced import input_frame, COLS, make, predict
class Advanced(unittest.TestCase):
    def test_input_adapter(self):
        x=pd.DataFrame({k:[0,1] for k in COLS})
        self.assertEqual(str(input_frame(x,"hist_gradient_boosting").station_code.dtype),"int64")
        for f in ("xgboost","lightgbm"):
            a=input_frame(x,f)
            self.assertEqual(str(a.station_code.dtype),"category")
            self.assertEqual(list(a.station_code.cat.categories),list(range(100)))
            self.assertEqual(list(a.columns),COLS)
    def test_all_estimators_predict_nonnegative(self):
        rng=np.random.default_rng(42)
        x=pd.DataFrame(rng.uniform(0,5,(150, len(COLS))),columns=COLS);x.station_code=np.arange(150)%3
        y=rng.poisson(4,150)
        for family,cfg in [("hist_gradient_boosting",dict(max_iter=3,max_leaf_nodes=5,learning_rate=.1)),("xgboost",dict(n_estimators=3,max_depth=3)),("lightgbm",dict(n_estimators=3,num_leaves=5))]:
            a=input_frame(x,family);model=make(family,cfg);model.fit(a,y)
            self.assertTrue(np.isfinite(predict(model,a)).all())
            self.assertTrue((predict(model,a)>=0).all())
if __name__=="__main__":unittest.main()
