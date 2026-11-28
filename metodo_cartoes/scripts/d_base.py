import pandas as pd, numpy as np
F=pd.read_pickle('fs_ref.pkl'); A=pd.read_pickle('api_matches.pkl'); L=pd.read_pickle('links.pkl'); api2fs=pd.read_pickle('api2fs.pkl')
num=lambda s:pd.to_numeric(s.astype(str).str.rstrip('%'),errors='coerce')
for c in ['ID','ID Casa','ID Fora','Gols Casa','Gols Fora','Amarelos Casa','Amarelos Fora','Vermelhos Casa','Vermelhos Fora','Faltas Casa','Faltas Fora','Escanteios Casa','Escanteios Fora','Total Chutes Casa','Total Chutes Fora','Chutes no Gol Casa','Chutes no Gol Fora']:
    F[c]=num(F[c])
F['Temporada_txt']=F.Temporada.astype(str); F['Temporada']=pd.to_numeric(F.Temporada_txt.str.extract(r'(\d{4})')[0])
neg=lambda c:F[c].where(F[c]>=0)
B=pd.DataFrame({'ID':F.ID,'fonte':'footystats','api_id':F.api_id,'Liga':F.Liga,'Temporada':F.Temporada,'Temporada_txt':F.Temporada_txt,'Data':F.Data,'Hora':F.Hora,'Status':F.Status,
 'Casa':F.Casa,'Fora':F.Fora,'team_casa':'fs'+F['ID Casa'].astype('Int64').astype(str),'team_fora':'fs'+F['ID Fora'].astype('Int64').astype(str),
 'gols_casa':F['Gols Casa'],'gols_fora':F['Gols Fora'],
 'cart_casa':neg('Amarelos Casa')+neg('Vermelhos Casa').fillna(0),'cart_fora':neg('Amarelos Fora')+neg('Vermelhos Fora').fillna(0),
 'falt_casa':F['Faltas Casa'].where(F['Faltas Casa']>0),'falt_fora':F['Faltas Fora'].where(F['Faltas Fora']>0),
 'esc_casa':neg('Escanteios Casa'),'esc_fora':neg('Escanteios Fora'),
 'chutes_casa':F['Total Chutes Casa'].where(F['Total Chutes Casa']>0),'chutes_fora':F['Total Chutes Fora'].where(F['Total Chutes Fora']>0),
 'sot_casa':neg('Chutes no Gol Casa'),'sot_fora':neg('Chutes no Gol Fora'),'arbitro':F.arbitro_u})
# times: API -> FS
tm=pd.concat([L[['home_id','ID Casa']].set_axis(['api','fs'],axis=1),L[['away_id','ID Fora']].set_axis(['api','fs'],axis=1)]).dropna()
tm=tm.groupby(['api','fs']).size().rename('n').reset_index().sort_values('n',ascending=False).drop_duplicates('api').set_index('api').fs
tkey=lambda a:f'fs{int(tm[a])}' if a in tm.index else f'api{a}'
# jogos só da API com estatísticas
linked=set(L.api_id)
X=A[~A.api_id.isin(linked)&A.api_yc_h.notna()].copy()
LIG={'comp_4540':'Argentina Primera División','comp_0499':'South America Copa Libertadores','comp_1615':'South America Copa Sudamericana','comp_5242':'Brazil Copa do Brasil'}
X['Liga']=X.comp.map(LIG)
ref=lambda r:(f'fs{int(api2fs[r])}' if r in api2fs.index else f'api{r}') if isinstance(r,str) else None
Y=pd.DataFrame({'ID':-(np.arange(len(X))+1),'fonte':'api','api_id':X.api_id.values,'Liga':X.Liga.values,'Temporada':X.data.dt.year.values,'Temporada_txt':X.data.dt.year.astype(str).values,
 'Data':X.data.dt.normalize().values,'Hora':X.data.dt.strftime('%H:%M:%S').values,'Status':'complete','Casa':X.home.values,'Fora':X.away.values,
 'team_casa':[tkey(a) for a in X.home_id],'team_fora':[tkey(a) for a in X.away_id],'gols_casa':X.home_goals.values,'gols_fora':X.away_goals.values,
 'cart_casa':(X.api_yc_h+X.api_rc_h.fillna(0)).values,'cart_fora':(X.api_yc_a+X.api_rc_a.fillna(0)).values,
 'falt_casa':X.api_f_h.values,'falt_fora':X.api_f_a.values,'esc_casa':X.api_ck_h.values,'esc_fora':X.api_ck_a.values,
 'chutes_casa':X.api_sh_h.values,'chutes_fora':X.api_sh_a.values,'sot_casa':X.api_sot_h.values,'sot_fora':X.api_sot_a.values,'arbitro':[ref(r) for r in X.api_ref]})
D=pd.concat([B,Y],ignore_index=True)
D['Data']=pd.to_datetime(D.Data)
for c in ['cart_casa','cart_fora','falt_casa','falt_fora']: D[c]=pd.to_numeric(D[c],errors='coerce')
D['cart_total']=D.cart_casa+D.cart_fora; D['falt_total']=D.falt_casa+D.falt_fora
D['ok']=D.Status.eq('complete')
D=D.sort_values(['Data','Hora','ID']).reset_index(drop=True)
D.to_pickle('base_unificada.pkl')
print(D.shape, D.fonte.value_counts().to_dict())
print(Y.groupby('Liga').agg(n=('ID','size'),arb=('arbitro','count'),de=('Data','min'),ate=('Data','max')))
print('times API ligados a FS nos jogos só-API: %.0f%%'%(100*np.mean([t.startswith('fs') for t in pd.concat([Y.team_casa,Y.team_fora])])))
