import { useState, useEffect, useRef } from 'react'
import { createChart, LineSeries, type Time, type IChartApi, type ISeriesApi, type LogicalRange } from 'lightweight-charts'
import { api } from '../api'
import type { Candle, LabRun } from '../types'
import { inferQuoteCurrency, normalizeCurrency, paperAccount, readPaperTrades, type PaperTrade } from '../paperLedger'
import './desk.css'

type Props = {
 bars:Candle[], symbol:string, tf:string, confirmed:boolean, setConfirmed:(v:boolean)=>void,
 theme:'dark'|'light',
 candlesError:string|null,
 replay:number|null, seek:(n:number|null)=>void, save:()=>void, connected:string,
 toggleAll:(v:boolean)=>void, lab:()=>void
}

function Comparison({bars,symbol,tf,theme}:{bars:Candle[],symbol:string,tf:string,theme:'dark'|'light'}){
 const host=useRef<HTMLDivElement>(null)
 const chartRef=useRef<IChartApi|null>(null)
 const lineRef=useRef<ISeriesApi<'Line'>|null>(null)
 const applyingData=useRef(false)
 const [other,setOther]=useState<Candle[]>([])
 const [comparisonStatus,setComparisonStatus]=useState('Chargement…')
 useEffect(()=>{
   let active=true
   setOther([])
   setComparisonStatus('Chargement…')
   api.getCandles(symbol,tf,undefined,6000,false).then(r=>{
     if(!active)return
     setOther(r.candles)
     setComparisonStatus(r.candles.length?'':'Aucune bougie disponible.')
   }).catch((error:unknown)=>{
     if(active)setComparisonStatus(error instanceof Error ? error.message : 'Historique indisponible.')
   })
   return ()=>{active=false}
 },[symbol,tf])
 useEffect(()=>{
   if(!host.current)return
   const chart=createChart(host.current,{autoSize:true})
   const line=chart.addSeries(LineSeries,{color:'#20c5b2',lineWidth:2,title:symbol})
   chartRef.current=chart
   lineRef.current=line
   const equal=(a:LogicalRange|null,b:LogicalRange)=>!!a && Math.abs(a.from-b.from)<1e-6 && Math.abs(a.to-b.to)<1e-6
   const sync=(e:Event)=>{
     const range=(e as CustomEvent<LogicalRange>).detail
     if(!range || equal(chart.timeScale().getVisibleLogicalRange(),range))return
     applyingData.current=true
     try{chart.timeScale().setVisibleLogicalRange(range)}
     finally{applyingData.current=false}
   }
   chart.timeScale().subscribeVisibleLogicalRangeChange(range=>{
     if(range && !applyingData.current)window.dispatchEvent(new CustomEvent('artemis-comparison-range',{detail:range}))
   })
   window.addEventListener('artemis-range',sync)
   return ()=>{window.removeEventListener('artemis-range',sync);chart.remove();chartRef.current=null;lineRef.current=null}
 },[symbol,tf])
 useEffect(()=>{
   chartRef.current?.applyOptions({layout:{background:{color:theme==='dark'?'#131925':'#ffffff'},textColor:theme==='dark'?'#a0afc7':'#333333'}})
 },[symbol,tf,theme])
 useEffect(()=>{
   if(!lineRef.current)return
   const byTime=new Map(other.map(c=>[c.time,c.close]))
   applyingData.current=true
   try{lineRef.current.setData(bars.map(c=>({time:c.time as Time,...(byTime.has(c.time)?{value:byTime.get(c.time)!}:{})})))}
   finally{applyingData.current=false}
   if(bars.length && other.length)window.dispatchEvent(new Event('artemis-comparison-ready'))
 },[bars,other,symbol,tf])
 return <section aria-label={`Comparaison ${symbol}`} style={{flexShrink:0}}>
   {comparisonStatus && <div role="status">{symbol} · {comparisonStatus}</div>}
   <div ref={host} style={{height:132}}/>
 </section>
}

export function Desk({bars,symbol,tf,theme,candlesError,confirmed,setConfirmed,replay,seek,save,connected,toggleAll,lab}:Props){
 const [open,show]=useState(false)
 const [profileName,setProfileName]=useState<string|null>(null)
 const [profileError,setProfileError]=useState('')
 const [compare,setCompare]=useState('')
 const [runs,setRuns]=useState<LabRun[]>([])
 const [allVersions,setAllVersions]=useState(false)
 const [hasMore,setHasMore]=useState(false)
 const [loadingRuns,setLoadingRuns]=useState(false)
 const [runError,setRunError]=useState('')
 const [verification,setVerification]=useState<Record<number,string>>({})
 const [migration,setMigration]=useState<any>()
 const [profiles,setProfiles]=useState<Record<string,string>>(()=>JSON.parse(localStorage.getItem('av.profiles')||'{}'))
 const [paperState]=useState(()=>readPaperTrades(localStorage.getItem('av.paper')))
 const [trades,record]=useState<PaperTrade[]>(paperState.trades)
 const [paperError,setPaperError]=useState<string|null>(paperState.error)
 const [currency,setCurrency]=useState(()=>inferQuoteCurrency(symbol))
 const [initialBalances,setInitialBalances]=useState<Record<string,number>>(()=>{
   try{const value=JSON.parse(localStorage.getItem('av.paper.initial')||'{}');return value && typeof value==='object' && !Array.isArray(value)?value:{}}catch{return {}}
 })
 const [qty,size]=useState(1)
 const [level,setLevel]=useState(0)
 const [volume,setVolume]=useState(0)
 const [alert,setAlert]=useState('')
 const [apiState,setApi]=useState('Connexion…')
 const [now,tick]=useState(Date.now())
 const [tracking,track]=useState<{run:LabRun,start:number}|null>(()=>JSON.parse(localStorage.getItem('av.tracking')||'null'))
 const [forward,report]=useState<any>()
 useEffect(()=>{
   report(null)
   localStorage.setItem('av.tracking',JSON.stringify(tracking))
   if(!tracking || apiState!=='API OK')return
   const c=new AbortController()
   const meta=tracking.run.params._v2
   const check=async()=>{
     try{
       const r=await fetch('/api/backtest/run',{method:'POST',signal:c.signal,headers:{'Content-Type':'application/json'},
         body:JSON.stringify({...meta.request,provider:meta.provider,limit:0,forward_start:tracking.start,forward_run_id:tracking.run.id,script_digest:meta.script,save_run:false})})
       if(!r.ok){const body=await r.json().catch(()=>({}));throw Error(body.detail || `HTTP ${r.status}`)}
       const data=await r.json()
       if(!c.signal.aborted)report(data)
     }catch(e){if(!c.signal.aborted)report({error:String(e)})}
   }
   check()
   const timer=setInterval(check,60000)
   return ()=>{clearInterval(timer);c.abort()}
 },[tracking,apiState])
 const [query,filter]=useState('')
 const last=bars.at(-1)
 const interval=Number(tf.slice(0,-1))*({m:60,h:3600,d:86400,w:604800,M:2592000}[tf.slice(-1)]||1)
 const gaps=bars.reduce((n,b,i)=>n+Number(i>0 && b.time-bars[i-1].time>interval*1.5),0)
 useEffect(()=>{
   const key=(e:KeyboardEvent)=>{
     if(e.ctrlKey && e.key.toLowerCase()==='k'){e.preventDefault();show(o=>!o)}
     if(e.key==='Escape')show(false)
   }
   window.addEventListener('keydown',key)
   const check=()=>{tick(Date.now());fetch('/api/health',{signal:AbortSignal.timeout(4000)}).then(r=>r.json()).then(r=>setApi(r.version==='2.0.0'?'API OK':'Redémarrer le backend v2')).catch(()=>setApi('API hors ligne'))}
   check()
   const timer=setInterval(check,15000)
   return ()=>{clearInterval(timer);window.removeEventListener('keydown',key)}
 },[])
 useEffect(()=>{
   if(!open)return
   const refresh=()=>fetch('/api/migration').then(r=>r.json()).then(setMigration).catch(()=>{})
   refresh()
   setLoadingRuns(true)
   setRunError('')
   api.listLabRuns(100).then(r=>{setRuns(r.runs);setHasMore(r.runs.length===100)})
     .catch(()=>{setRuns([]);setRunError('Impossible de charger les expériences.')})
     .finally(()=>setLoadingRuns(false))
   const t=setInterval(refresh,2000)
   return ()=>clearInterval(t)
 },[open])
 useEffect(()=>{setLevel(0);setAlert('')},[symbol,tf])
 useEffect(()=>setCurrency(inferQuoteCurrency(symbol)),[symbol])
 useEffect(()=>{
   if(last && !replay && (connected==='Flux connecté' || connected==='Relevé actualisé') && level>0 && last.close>=level && last.volume>=volume){
     setAlert(symbol+' ≥ '+level+' · volume ≥ '+volume);setLevel(0)
   }
 },[last,level,volume,symbol,replay,connected])
 const quote=normalizeCurrency(currency)
 const configuredInitial=initialBalances[quote]
 const initial=Number.isFinite(configuredInitial) && configuredInitial>0 ? configuredInitial : 10000
 const account=paperAccount(trades,quote,symbol,initial)
 const legacy=paperAccount(trades,null,symbol,10000)
 const held=account.held
 const seenOriginals=new Set<number>()
 const visibleRuns=runs.filter(r=>{
   const original=r.params._original
   if(original == null)return true
   if(seenOriginals.has(original))return allVersions
   seenOriginals.add(original)
   return true
 })
 async function loadMoreRuns(){
   const lastId=runs.at(-1)?.id
   if(!lastId || loadingRuns)return
   setLoadingRuns(true);setRunError('')
   try{
     const next=await api.listLabRuns(100,lastId)
     setRuns(prev=>[...prev,...next.runs.filter(r=>!prev.some(p=>p.id===r.id))])
     setHasMore(next.runs.length===100)
   }catch{setRunError('Impossible de charger les expériences suivantes.')}
   finally{setLoadingRuns(false)}
 }
 const cash=account.cash
 function saveProfile(){
   const name=profileName?.trim()
   if(!name)return
   try {
     save()
     const layout=localStorage.getItem('artemisview_layout_v1')
     if(!layout)throw new Error('Profil indisponible')
     const next={...profiles,[name]:layout}
     localStorage.setItem('av.profiles',JSON.stringify(next))
     setProfiles(next)
     setProfileName(null)
   } catch {
     setProfileError('Impossible de sauvegarder le profil.')
   }
 }
 function restoreProfile(layout:string){
   try {
     sessionStorage.setItem('av.pendingProfile',layout)
     location.reload()
   } catch {
     setProfileError('Impossible de restaurer le profil.')
   }
 }
 function updateInitial(value:string){
   const amount=Number(value)
   if(!quote || !Number.isFinite(amount) || amount<=0 || account.trades.length)return
   const next={...initialBalances,[quote]:amount}
   try{localStorage.setItem('av.paper.initial',JSON.stringify(next));setInitialBalances(next)}catch{setPaperError('Impossible de sauvegarder le capital simulé.')}
 }
 function trade(side:number){
   if(!last || replay || !quote || paperError || !(qty>0) || !Number.isFinite(qty))return
   const fee=last.close*qty*.001
   if(side>0?cash<last.close*qty+fee:held<qty)return
   const next=[...trades,{symbol,currency:quote,price:last.close,time:Date.now(),qty:side*qty,fee}]
   try{localStorage.setItem('av.paper',JSON.stringify(next));record(next)}catch{setPaperError('Impossible de sauvegarder la transaction simulée.')}
 }
 return <>
 <div className="av-strip">
 <button onClick={()=>show(!open)}>Atelier · Ctrl K</button>
 <button onClick={()=>setConfirmed(!confirmed)}>{confirmed?'Clôtures':'Temps réel'}</button>
 <span>{apiState} · {connected} · {last?Math.round((now/1000-last.time)/60)+' min depuis ouverture':'Aucune bougie'} · {gaps} intervalles longs</span>
 {candlesError && <span role="alert">Historique : {candlesError}</span>}
 {alert && <button onClick={()=>setAlert('')}>{alert} ×</button>}
 {replay!==null && <><input type="range" min={1} max={bars.length} value={replay} onChange={e=>seek(+e.target.value)}/><button onClick={()=>seek(Math.min(bars.length,replay+1))}>+1</button><button onClick={()=>seek(null)}>Quitter replay</button></>}
 </div>
 {compare && <Comparison symbol={compare} tf={tf} theme={theme} bars={replay?bars.slice(0,replay):bars}/>}
 {open && <aside className="av-desk">
 <header><strong>Atelier · {symbol}</strong><button onClick={()=>show(false)}>Fermer ×</button></header>
 <input autoFocus placeholder="Chercher une commande" value={query} onChange={e=>filter(e.target.value)}/>
 {Object.entries({
 'Graphique et replay':()=>{seek(Math.max(1,bars.length-100));show(false)},
 'Laboratoire':()=>{lab();show(false)},
 'Comparer BTC/USDT':()=>setCompare('BTC/USDT'),
 'Comparer ETH/USDT':()=>setCompare('ETH/USDT'),
 'Fermer la comparaison':()=>setCompare(''),
 'Masquer les indicateurs':()=>toggleAll(false),
 'Afficher les indicateurs':()=>toggleAll(true),
 'Enregistrer le profil':()=>{setProfileError('');setProfileName('')}
 }).filter(([k])=>k.toLowerCase().includes(query.toLowerCase())).map(([k,f])=><button key={k} onClick={f}>{k}</button>)}
 <h4>Profils et groupes d’indicateurs</h4>
 {profileName!==null && <form onSubmit={e=>{e.preventDefault();saveProfile()}}>
   <label>Nom du profil <input autoFocus value={profileName} onChange={e=>setProfileName(e.target.value)}/></label>
   <button type="submit" disabled={!profileName.trim()}>Enregistrer</button>
   <button type="button" onClick={()=>{setProfileName(null);setProfileError('')}}>Annuler</button>
 </form>}
 {profileError && <p role="alert">{profileError}</p>}
 {Object.entries(profiles).map(([k,v])=><button key={k} onClick={()=>restoreProfile(v)}>{k}</button>)}
 <h4>Alerte locale · actif courant</h4>
 Prix ≥ <input type="number" value={level} onChange={e=>setLevel(+e.target.value)}/> Volume ≥ <input type="number" value={volume} onChange={e=>setVolume(+e.target.value)}/>
 <p>{level?'Active jusqu’au déclenchement ou au changement de marché':'Saisir un prix positif pour activer'}</p>
 <h4>Simulation locale · frais 0,1 %</h4>
 <label>Devise de cotation <input aria-label="Devise de cotation" value={currency} disabled={!!inferQuoteCurrency(symbol)} maxLength={12} onChange={e=>setCurrency(e.target.value.toUpperCase())} placeholder="ex. USD"/></label>
 <label>Capital initial <input aria-label="Capital initial simulé" type="number" min="0.01" value={initial} disabled={!quote || account.trades.length>0 || !!paperError} onChange={e=>updateInitial(e.target.value)}/></label>
 <p>Compte {quote || 'à renseigner'} · Liquidités {cash.toFixed(2)} · Position {held.toFixed(6)} · Valeur {last?(held*last.close).toFixed(2):'—'}</p>
 <p>Comptes séparés par devise, sans conversion. Dernier cours affiché : {connected}.</p>
 {paperError && <p role="alert">{paperError}</p>}
 <input type="number" min={0} value={qty} onChange={e=>size(+e.target.value)}/>
 <button disabled={!!replay || !last || !quote || !!paperError || !(qty>0) || !Number.isFinite(qty) || cash<qty*last.close*1.001} onClick={()=>trade(1)}>Achat fictif</button>
 <button disabled={!!replay || !last || !quote || !!paperError || !(qty>0) || !Number.isFinite(qty) || held<qty} onClick={()=>trade(-1)}>Vente fictive</button>
 {account.trades.slice().reverse().map((t,i)=><p key={`${t.time}-${i}`}>{new Date(t.time).toLocaleString()} · {t.symbol} · {t.qty} × {t.price} {quote} · frais {t.fee}</p>)}
 {legacy.trades.length>0 && <details><summary>Anciennes transactions sans devise · {legacy.trades.length}</summary><p>Historique conservé. Son ancien solde additionnait éventuellement plusieurs devises et ne peut pas être converti automatiquement.</p>{legacy.trades.slice().reverse().map((t,i)=><p key={`${t.time}-${i}`}>{new Date(t.time).toLocaleString()} · {t.symbol} · {t.qty} × {t.price} · frais {t.fee}</p>)}</details>}
 <h4>Suivi prospectif sur clôtures</h4>
 {tracking ? <><p>#{tracking.run.id} · {tracking.run.strategy_id} · {tracking.run.symbol} · depuis {new Date(tracking.start*1000).toLocaleString()}</p>
 <p>Historique {tracking.run.metrics.net_profit_pct}% · Suivi {forward?.metrics ? forward.metrics.net_profit_pct+'% · position '+forward.open_quantity : forward?.error || 'En attente de clôture'}</p>
 <button onClick={()=>track(null)}>Arrêter le suivi</button>
 <details><summary>Transactions simulées</summary><pre>{JSON.stringify(forward?.trades,null,2)}</pre></details></> : <p>Ouvrir une expérience v2 pour démarrer.</p>}
 <h4>Reprise des archives · {migration ? migration.done+'/'+migration.total+' · '+migration.status : '· API v2 requise'}</h4>
 <button disabled={!migration} onClick={()=>fetch('/api/migration/'+(migration?.status==='running'?'cancel':'start'),{method:'POST'})}>{migration?.status==='running'?'Annuler':'Reprendre'}</button>
 <details><summary>Bilan</summary>{migration?.details?.map((d:any)=><details key={d.id}><summary>#{d.id} {d.strategy} · {d.status} {d.reason}</summary><pre>{JSON.stringify({valeurs_par_defaut:d.defaults, valeurs_remplacees:d.replaced, cles_ignorees:d.ignored, hypotheses:d.assumptions},null,2)}</pre></details>)}</details>
 <h4>Bibliothèque · {runs.length} expériences chargées</h4>
 <button onClick={()=>setAllVersions(!allVersions)}>{allVersions?'Masquer les reprises antérieures':'Afficher toutes les reprises chargées'}</button>
 {runError && <p role="alert">{runError}</p>}
 {visibleRuns.map(r=><details key={r.id}><summary>#{r.id} {r.strategy_id} · {r.symbol} {r.timeframe} · {r.metrics.net_profit_pct}% · {r.params._v2?'v2':'Archive'} {r.params._original?' ← #'+r.params._original:''}</summary>{r.params._v2?.snapshot_format===2 && !tracking && <button onClick={()=>track({run:r,start:Math.ceil(Date.now()/1000)})}>Suivre cette stratégie</button>}
 {r.params._v2 && r.params._v2.snapshot_format!==2 && <p>Suivi indisponible : versions de référence incomplètes. Relancer le backtest pour créer une nouvelle expérience.</p>}
 {r.params._v2 && <button onClick={async()=>{setVerification(v=>({...v,[r.id]:'Vérification en cours…'}));try{const result=await api.verifyLabRun(r.id);setVerification(v=>({...v,[r.id]:result.status==='match'?'Métriques et périodes identiques avec les instantanés disponibles. '+result.limitations:'Résultats différents : '+result.differences.join(', ')}))}catch(e){setVerification(v=>({...v,[r.id]:'Vérification impossible · '+String(e)}))}}}>Vérifier avec les instantanés</button>}
 {verification[r.id] && <p role="status">{verification[r.id]}</p>}<pre>{JSON.stringify(r,null,2)}</pre></details>)}
 {hasMore && <button onClick={loadMoreRuns} disabled={loadingRuns}>{loadingRuns?'Chargement…':'Charger les expériences précédentes'}</button>}
 </aside>}
 </>
}
