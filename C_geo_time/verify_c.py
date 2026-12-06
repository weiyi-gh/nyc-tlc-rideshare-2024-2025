from pathlib import Path
import io, zipfile
from decimal import Decimal
import pandas as pd
p=Path(__file__).resolve().parent
with zipfile.ZipFile(p.parent/'project_sources/05-nyc-tlc-a-sample-pilot-v1.zip') as z:
 raw=pd.read_parquet(io.BytesIO(z.read('trip_sample.parquet')))
out=pd.read_parquet(p/'trip_geo_time.parquet');s=pd.read_csv(p/'geo_time_summary.csv')
assert len(raw)==len(out)==483060 and raw.sample_id.is_unique and out.sample_id.is_unique
assert set(raw.sample_id)==set(out.sample_id)
# Independently select rows across periods and years from the original A sample.
sel=out[out.is_a_candidate & out.both_nyc5 & out.wait_valid & out.earnings_valid_pre_b]
chosen=pd.concat([sel[(sel.source_month=='2024-01')&(sel.period==period)].head(1) for period in ['other','peak','offpeak']]+[sel[(sel.source_month=='2025-07')&(sel.period==period)].head(1) for period in ['peak','offpeak']])
rows=[]
for _,o in chosen.iterrows():
 r=raw.loc[raw.sample_id.eq(o.sample_id)].iloc[0]
 seconds=int((r.pickup_datetime-r.request_datetime).total_seconds())
 pay=Decimal(str(r.driver_pay))*Decimal(3600)/Decimal(int(r.trip_time))
 assert abs(seconds/60-o.wait_minutes)<1e-9
 assert abs(float(pay)-o.occupied_hourly_pay)<1e-9
 rows.append(dict(sample_id=o.sample_id,request_local=str(r.request_datetime),pickup_local=str(r.pickup_datetime),wait_seconds_manual=seconds,wait_minutes_manual=seconds/60,wait_minutes_output=o.wait_minutes,driver_pay_usd=r.driver_pay,trip_time_seconds=r.trip_time,hourly_pay_manual=float(pay),hourly_pay_output=o.occupied_hourly_pay,result='PASS'))
pd.DataFrame(rows).to_csv(p/'manual_check_5.csv',index=False,encoding='utf-8-sig')
summary=s[s.group_type.isin(['距离×时段','行政区×时段'])]
assert (summary.orders_n>=1000).all()
assert (summary.wait_valid_n<=summary.orders_n).all()
assert (summary.earnings_valid_pre_b_n<=summary.orders_n).all()
for scope,part in [('五区全部',sel),('五区不含机场',sel[~sel.airport_endpoint])]:
 pass
print('PASS 5 manual rows; min_orders',summary.orders_n.min(),'min_wait_valid',summary.wait_valid_n.min(),'min_earnings_valid',summary.earnings_valid_pre_b_n.min())
print('uncertain_request',int(out.request_timezone_uncertain.sum()),'uncertain_pickup',int(out.pickup_timezone_uncertain.sum()))
