from pathlib import Path
import numpy as np
import pandas as pd
root=Path(__file__).resolve().parent
d=pd.read_parquet(root/'trip_geo_time.parquet')
d=d.loc[d.is_a_candidate & d.both_nyc5].copy()
d['distance_group']=pd.cut(d.trip_miles,bins=[0.1,2,5,10,100],labels=['0.1–2','>2–5','>5–10','>10–100'],include_lowest=True)
d['period_cn']=d.period.map({'peak':'高峰','offpeak':'平峰','other':'其他'})
outputs=[]
for scope,part in [('五区全部',d),('五区不含机场',d.loc[~d.airport_endpoint])]:
 for group,columns in [('总体',[]),('距离',['distance_group']),('时段',['period_cn']),('上车行政区',['pu_borough']),('距离×时段',['distance_group','period_cn']),('行政区×时段',['pu_borough','period_cn'])]:
  data=part.loc[part.distance_group.notna()] if 'distance_group' in columns else part
  if columns: iterator=data.groupby(columns,observed=True,dropna=False)
  else: iterator=[((),data)]
  for key,x in iterator:
   key=key if isinstance(key,tuple) else (key,)
   w=x.loc[x.wait_valid,'wait_minutes']; earn=x.loc[x.earnings_valid_pre_b]
   outputs.append({'sample_version':x.sample_version.iloc[0], 'scope':scope,'group_type':group,**dict(zip(columns,map(str,key))), 'orders_n':len(x),'wait_valid_n':len(w),'wait_median_min':w.median(),'wait_p90_min':w.quantile(.9),'earnings_valid_pre_b_n':len(earn),'driver_pay_total_usd':earn.driver_pay.sum(),'occupied_hours_total':earn.trip_time.sum()/3600,'occupied_pay_per_hour_usd':earn.driver_pay.sum()*3600/earn.trip_time.sum() if len(earn) else np.nan})
s=pd.DataFrame(outputs)
s.to_csv(root/'geo_time_summary.csv',index=False,encoding='utf-8-sig')
print(s.loc[s.group_type.isin(['总体','距离','时段','上车行政区']),['scope','group_type','distance_group','period_cn','pu_borough','orders_n','wait_valid_n','wait_median_min','wait_p90_min','earnings_valid_pre_b_n','occupied_pay_per_hour_usd']].to_string(index=False))
print('summary rows',len(s))
