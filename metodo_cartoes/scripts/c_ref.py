import pandas as pd, numpy as np
A=pd.read_pickle('api_matches.pkl'); F=pd.read_pickle('fs_raw.pkl'); L=pd.read_pickle('links.pkl')
F['fs_ref']=pd.to_numeric(F['ID Árbitro'],errors='coerce').where(lambda x:x>0)
X=L.merge(A[['api_id','api_ref','api_ref_nome','data']],on='api_id').merge(F[['ID','fs_ref']],on='ID')
both=X.dropna(subset=['api_ref','fs_ref'])
print('jogos com árbitro nas duas fontes:',len(both))
cnt=both.groupby(['api_ref','fs_ref']).size().rename('n').reset_index()
tot=cnt.groupby('api_ref').n.transform('sum'); cnt['share']=cnt.n/tot
mp=cnt.sort_values('n',ascending=False).drop_duplicates('api_ref')
mp=mp[(mp.share>=0.6)]
print('árbitros da API:',A.api_ref.nunique(),' ligados a ID FootyStats:',len(mp),' (consistência média %.0f%%)'%(100*mp.share.mean()))
print('IDs FootyStats usados por mais de um árbitro API:',mp.fs_ref.duplicated().sum())
mp=mp.drop_duplicates('fs_ref')
api2fs=mp.set_index('api_ref').fs_ref
# referee unificado por jogo
amap=A.set_index('api_id').api_ref
F=F.merge(L[['api_id','ID']],on='ID',how='left')
F['api_ref']=F.api_id.map(amap)
def unif(fs,api):
    if pd.notna(fs): return f'fs{int(fs)}'
    if pd.notna(api):
        return f'fs{int(api2fs[api])}' if api in api2fs.index else f'api{api}'
    return None
F['arbitro_u']=[unif(a,b) for a,b in zip(F.fs_ref,F.api_ref)]
F['Data']=pd.to_datetime(F.Data)
F['ano']=F.Data.dt.year
print(F[F.Data>='2024-07-01'].groupby('Liga').agg(n=('ID','size'),fs=('fs_ref','count'),unif=('arbitro_u','count')).query('n>300').assign(pct=lambda x:(x.unif/x.n).round(2)).sort_values('n',ascending=False).head(25).to_string())
F.drop(columns=['api_ref']).to_pickle('fs_ref.pkl'); api2fs.to_pickle('api2fs.pkl')
# nomes dos árbitros
nm=A.dropna(subset=['api_ref']).drop_duplicates('api_ref').set_index('api_ref').api_ref_nome
pd.DataFrame({'api_ref':nm.index,'nome':nm.values,'fs_ref':[api2fs.get(i) for i in nm.index]}).to_csv('arbitros_nomes.csv',index=False)
