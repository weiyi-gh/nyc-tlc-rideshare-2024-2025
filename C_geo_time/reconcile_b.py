from pathlib import Path
import io,zipfile
import pandas as pd
p=Path(__file__).resolve().parent
c=pd.read_parquet(p/'trip_geo_time.parquet')
with zipfile.ZipFile(p.parent/'project_sources/06-B_1.0.zip') as z:
 b=pd.read_parquet(io.BytesIO(z.read('B_1.0/trip_fares.parquet')))
assert len(c)==len(b)==483060 and c.sample_id.is_unique and b.sample_id.is_unique
assert set(c.sample_id)==set(b.sample_id)
for col in ('driver_pay','trip_time','trip_miles'):
 x=c[['sample_id',col]].merge(b[['sample_id',col]],on='sample_id',validate='one_to_one',suffixes=('_c','_b'))
 assert x[f'{col}_c'].equals(x[f'{col}_b'])
c=c.merge(b[['sample_id','valid_flag']].rename(columns={'valid_flag':'b_valid_flag'}),on='sample_id',validate='one_to_one')
c['earnings_valid_with_b']=c.earnings_valid_pre_b & c.b_valid_flag
c.to_parquet(p/'trip_geo_time_b_checked.parquet',index=False)
rows=[]
for scope,x in [('五区全部',c[c.c_main_scope]),('五区不含机场',c[c.c_main_scope & ~c.airport_endpoint])]:
 for grouping,keys in [('总体',[]),('距离',['distance_group']),('时段',['period']),('上车行政区',['pu_borough']),('距离×时段',['distance_group','period']),('行政区×时段',['pu_borough','period'])]:
  x=x.copy();x['distance_group']=pd.cut(x.trip_miles,[0.1,2,5,10,100],labels=['0.1–2','>2–5','>5–10','>10–100'],include_lowest=True)
  it=x.groupby(keys,observed=True) if keys else [((),x)]
  for key,g in it:
   key=key if isinstance(key,tuple) else (key,)
   old=g[g.earnings_valid_pre_b];new=g[g.earnings_valid_with_b]
   rate=lambda a:a.driver_pay.sum()*3600/a.trip_time.sum() if len(a) else float('nan')
   rows.append(dict(scope=scope,group_type=grouping,**dict(zip(keys,map(str,key))),orders_n=len(g),c_valid_n=len(old),b_valid_n=int(g.b_valid_flag.sum()),both_valid_n=len(new),c_only_n=int((g.earnings_valid_pre_b & ~g.b_valid_flag).sum()),b_only_n=int((~g.earnings_valid_pre_b & g.b_valid_flag).sum()),rate_c=rate(old),rate_with_b=rate(new),rate_change=rate(new)-rate(old)))
pd.DataFrame(rows).to_csv(p/'b_c_reconciliation.csv',index=False,encoding='utf-8-sig')
print(pd.DataFrame(rows).query("group_type == '总体'").to_string(index=False))
