from pathlib import Path
import io, zipfile
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / 'project_sources'
OUT = Path(__file__).resolve().parent
with zipfile.ZipFile(SRC / '05-nyc-tlc-a-sample-pilot-v1.zip') as z:
    d = pd.read_parquet(io.BytesIO(z.read('trip_sample.parquet')))
with zipfile.ZipFile(SRC / '04-tlc-taxi-zones.zip') as z:
    name = next(n for n in z.namelist() if n.endswith('taxi_zone_lookup.csv'))
    zones = pd.read_csv(io.BytesIO(z.read(name)))
assert d.sample_id.is_unique and len(d) == 483060
for prefix, key in [('pu', 'PULocationID'), ('do', 'DOLocationID')]:
    lookup = zones.rename(columns={'LocationID': key, 'Borough': f'{prefix}_borough', 'Zone': f'{prefix}_zone', 'service_zone': f'{prefix}_service_zone'})
    d = d.merge(lookup, on=key, how='left', validate='many_to_one')
assert len(d) == 483060 and d.sample_id.is_unique
five = {'Manhattan', 'Brooklyn', 'Queens', 'Bronx', 'Staten Island'}
d['both_nyc5'] = d.pu_borough.isin(five) & d.do_borough.isin(five)
d['airport_endpoint'] = d.pu_zone.str.contains('Airport', case=False, na=False) | d.do_zone.str.contains('Airport', case=False, na=False)
d['route'] = d.PULocationID.astype(str) + '-' + d.DOLocationID.astype(str)
d['pickup_local_date'] = d.pickup_datetime.dt.date.astype('string')
d['year_month'] = d.pickup_datetime.dt.strftime('%Y-%m')
d['weekday'] = d.pickup_datetime.dt.dayofweek  # Mon=0
d['hour'] = d.pickup_datetime.dt.hour
workday = d.weekday.lt(5)
d['period'] = np.select([workday & ((d.hour.between(7, 9)) | (d.hour.between(16, 18))), workday & d.hour.between(10, 15)], ['peak', 'offpeak'], default='other')
# TLC clock times are naive New York wall times. Keep ambiguous/nonexistent clock times unmatched.
for col, dest in [('request_datetime', 'request_utc'), ('pickup_datetime', 'pickup_utc')]:
    localized = d[col].dt.tz_localize('America/New_York', ambiguous='NaT', nonexistent='NaT')
    d[dest] = localized.dt.tz_convert('UTC')
    d[col.replace('_datetime', '_timezone_uncertain')] = d[col].notna() & localized.isna()
secs = (d.pickup_utc - d.request_utc).dt.total_seconds()
d['wait_minutes_raw'] = secs / 60
d['wait_valid'] = secs.between(0, 7200, inclusive='both')
d['wait_minutes'] = d.wait_minutes_raw.where(d.wait_valid)
d['wait_invalid_reason'] = np.select([d.request_timezone_uncertain | d.pickup_timezone_uncertain, secs.isna(), secs.lt(0), secs.gt(7200)], ['timezone_uncertain', 'timestamp_missing', 'negative', 'over_120_minutes'], default='valid')
d['distance_valid'] = d.trip_miles.between(0.1, 100)
d['duration_valid'] = d.trip_time.between(60, 10800)
d['pay_valid_pre_b'] = d.driver_pay.gt(0) & d.driver_pay.le(500)
d['earnings_valid_pre_b'] = d.distance_valid & d.duration_valid & d.pay_valid_pre_b
d['occupied_hourly_pay'] = (d.driver_pay * 3600 / d.trip_time.where(d.earnings_valid_pre_b)).where(d.earnings_valid_pre_b)
d['c_main_scope'] = d.is_a_candidate & d.both_nyc5
assert d.sample_id.is_unique and len(d) == 483060
output = OUT / 'trip_geo_time.parquet'
d.to_parquet(output, index=False)
c = d.loc[d.c_main_scope]
print('output', output, 'rows', len(d), 'main_scope', len(c))
print('period', c.period.value_counts().to_dict())
print('timezone_uncertain_request', int(c.request_timezone_uncertain.sum()), 'pickup', int(c.pickup_timezone_uncertain.sum()))
print('wait_valid', int(c.wait_valid.sum()), 'invalid_reasons', c.loc[~c.wait_valid, 'wait_invalid_reason'].value_counts().to_dict())
print('earnings_valid_pre_b', int(c.earnings_valid_pre_b.sum()))
print('wait_median', c.wait_minutes.median(), 'wait_p90', c.wait_minutes.quantile(.9))
print('occupied_pay_rate', c.loc[c.earnings_valid_pre_b, 'driver_pay'].sum() * 3600 / c.loc[c.earnings_valid_pre_b, 'trip_time'].sum())
