from pathlib import Path
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
p=Path(__file__).resolve().parent;s=pd.read_csv(p/'geo_time_summary.csv');plt.rcParams['font.family']='DejaVu Sans'
period=['平峰','高峰']; dist=['0.1–2','>2–5','>5–10','>10–100']; bor=['Manhattan','Brooklyn','Queens','Bronx','Staten Island']
for kind,index,order,filename in [('距离×时段','distance_group',dist,'distance_period.png'),('行政区×时段','pu_borough',bor,'borough_period.png')]:
 x=s[(s.scope=='五区全部')&(s.group_type==kind)&s.period_cn.isin(period)]
 fig,axs=plt.subplots(1,2,figsize=(11,4.2)); labels=order
 for ax,(metric,title,unit) in zip(axs,[('wait_median_min','Median passenger wait','Minutes'),('occupied_pay_per_hour_usd','Driver pay per occupied hour','USD / hour')]):
  for name,color,marker in [('平峰','#447a9c','o'),('高峰','#d08458','s')]:
   t=x[x.period_cn==name].set_index(index).reindex(order)
   ax.plot(range(len(order)),t[metric],marker=marker,label='Off-peak' if name=='平峰' else 'Peak',color=color)
  ax.set_xticks(range(len(order)),labels,rotation=20 if kind=='行政区×时段' else 0,ha='right' if kind=='行政区×时段' else 'center');ax.set_title(title);ax.set_ylabel(unit);ax.grid(axis='y',alpha=.2)
 axs[1].legend(frameon=False);fig.suptitle('NYC five-borough rides | A sample pilot v1');fig.tight_layout();fig.savefig(p/filename,dpi=180);plt.close(fig)
print(s[(s.scope=='五区全部')&(s.group_type=='距离×时段')][['distance_group','period_cn','orders_n','wait_median_min','occupied_pay_per_hour_usd']].to_string(index=False))
