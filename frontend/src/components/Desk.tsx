import { useState, useEffect, useRef } from 'react'
import { createChart, LineSeries, type Time } from 'lightweight-charts'
import { api } from '../api'
import type { Candle, LabRun } from '../types'
import './desk.css'

type Trade = {symbol:string, price:number, qty:number, time:number, fee:number}
type Props = {
 bars:Candle[], symbol:string, tf:string, confirmed:boolean, setConfirmed:(v:boolean)=>void,
 replay:number|null, seek:(n:number|null)=>void, save:()=>void, connected:string,
 toggleAll:(v:boolean)=>void, lab:()=>void
}

function Comparison({bars,symbol,tf}:{bars:Candle[],symbol:string,tf:string}){
 const host=useRef<HTMLDivElement>(null)
 const [other,setOther]=useState<Candle[]>([])
 useEffect(()=>{
   let active=true
   setOther([])
   api.getCandles(symbol,tf,undefined,6000,false).then(r=>{if(active)setOther(r.candles)}).catch(()=>{})
   return ()=>{active=false}
 },[symbol,tf])
 useEffect(()=>{
   if(!host.current || !other.length || !bars.length)return
   const chart=createChart(host.current,{autoSize:true,layout:{background:{color:'#131925'},textColor:'#a0afc7'}})
   const byTime=new Map(other.map(c=>[c.time,c.close]))
   const line=chart.addSeries(LineSeries,{color:'#20c5b2',lineWidth:2,title:symbol})
   line.setData(bars.map(c=>({time:c.time as Time,...(byTime.has(c.time)?{value:byTime.get(c.time)!}:{})})))
   const sync=(e:Event)=>chart.timeScale().setVisibleLogicalRange((e as CustomEvent).detail)
   window.addEventListener('artemis-range',sync)
   chart.timeScale().setVisibleLogicalRange({from:Math.max(0,bars.length-100),to:bars.length})
   return ()=>{window.removeEventListener('artemis-range',sync);chart.remove()}
 },[bars,other,symbol])
 return <div ref={host} style={{height:132,flexShrink:0}}>{!other.length && 'Comparaison · en attente de données'}</div>
}

export function Desk({bars,symbol,tf,confirmed,setConfirmed,replay,seek,save,connected,toggleAll,lab}:Props){
 const [open,show]=useState(false)
 const [compare,setCompare]=useState('')
 const [runs,setRuns]=useState<LabRun[]>([])
 const [allVersions,setAllVersions]=useState(false)
 const [hasMore,setHasMore]=useState(false)
 const [loadingRuns,setLoadingRuns]=useState(false)
 const [runError,setRunError]=useState('')
 const [verification,setVerification]=useState<Record<number,string>>({})
 const [migration,setMigration]=useState<any>()
 const [profiles,setProfiles]=useState<Record<string,string>>(()=>JSON.parse(localStorage.getItem('av.profiles')||'{}'))
 const [trades,record]=useState<Trade[]>(()=>JSON.parse(localStorage.getItem('av.paper')||'[]'))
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
         body:JSON.stringify({...meta.request,provider:meta.provider,limit:0,forward_start:tracking.start,script_digest:meta.script,save_run:false})})
       if(!r.ok)throw Error(await r.text())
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
 useEffect(()=>{
   if(last && !replay && level>0 && last.close>=level && last.volume>=volume){
     setAlert(symbol+' ≥ '+level+' · volume ≥ '+volume);setLevel(0)
   }
 },[last,level,volume,symbol,replay])
 const held=trades.filter(t=>t.symbol===symbol).reduce((a,t)=>a+t.qty,0)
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
 const cash=trades.reduce((a,t)=>a-t.qty*t.price-t.fee,10000)
 function trade(side:number){
   if(!last || replay || !(qty>0) || !Number.isFinite(qty))return
   const fee=last.close*qty*.001
   if(side>0?cash<last.close*qty+fee:held<qty)return
   const next=[...trades,{symbol,price:last.close,time:Date.now(),qty:side*qty,fee}]
   localStorage.setItem('av.paper',JSON.stringify(next));record(next)
 }
 return <>
 <div className="av-strip">
 <button onClick={()=>show(!open)}>Atelier · Ctrl K</button>
 <button onClick={()=>setConfirmed(!confirmed)}>{confirmed?'Clôtures':'Temps réel'}</button>
 <span>{apiState} · {connected} · {last?Math.round((now/1000-last.time)/60)+' min depuis ouverture':'Aucune bougie'} · {gaps} intervalles longs</span>
 {alert && <button onClick={()=>setAlert('')}>{alert} ×</button>}
 {replay!==null && <><input type="range" min={1} max={bars.length} value={replay} onChange={e=>seek(+e.target.value)}/><button onClick={()=>seek(Math.min(bars.length,replay+1))}>+1</button><button onClick={()=>seek(null)}>Quitter replay</button></>}
 </div>
 {compare && <Comparison symbol={compare} tf={tf} bars={replay?bars.slice(0,replay):bars}/>}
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
 'Enregistrer le profil':()=>{const name=prompt('Nom du profil');if(name){save();const next={...profiles,[name]:localStorage.getItem('artemisview_layout_v1')||'{}'};localStorage.setItem('av.profiles',JSON.stringify(next));setProfiles(next)}}
 }).filter(([k])=>k.toLowerCase().includes(query.toLowerCase())).map(([k,f])=><button key={k} onClick={f}>{k}</button>)}
 <h4>Profils et groupes d’indicateurs</h4>
 {Object.entries(profiles).map(([k,v])=><button key={k} onClick={()=>{localStorage.setItem('artemisview_layout_v1',v);location.reload()}}>{k}</button>)}
 <h4>Alerte locale · actif courant</h4>
 Prix ≥ <input type="number" value={level} onChange={e=>setLevel(+e.target.value)}/> Volume ≥ <input type="number" value={volume} onChange={e=>setVolume(+e.target.value)}/>
 <p>{level?'Active jusqu’au déclenchement ou au changement de marché':'Saisir un prix positif pour activer'}</p>
 <h4>Simulation locale · frais 0,1 %</h4>
 <p>Liquidités {cash.toFixed(2)} · Position {held.toFixed(6)} · Valeur {last?(held*last.close).toFixed(2):'—'}</p>
 <input type="number" min={0} value={qty} onChange={e=>size(+e.target.value)}/>
 <button disabled={!!replay || !last || cash<qty*last.close*1.001} onClick={()=>trade(1)}>Achat fictif</button>
 <button disabled={!!replay || held<qty} onClick={()=>trade(-1)}>Vente fictive</button>
 {trades.slice().reverse().map(t=><p key={t.time}>{new Date(t.time).toLocaleString()} · {t.symbol} · {t.qty} × {t.price}</p>)}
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
 {visibleRuns.map(r=><details key={r.id}><summary>#{r.id} {r.strategy_id} · {r.symbol} {r.timeframe} · {r.metrics.net_profit_pct}% · {r.params._v2?'v2':'Archive'} {r.params._original?' ← #'+r.params._original:''}</summary>{r.params._v2 && !tracking && <button onClick={()=>track({run:r,start:Math.ceil(Date.now()/1000)})}>Suivre cette stratégie</button>}
 {r.params._v2 && <button onClick={async()=>{setVerification(v=>({...v,[r.id]:'Vérification en cours…'}));try{const result=await api.verifyLabRun(r.id);setVerification(v=>({...v,[r.id]:result.status==='match'?'Métriques et périodes identiques avec les instantanés disponibles. '+result.limitations:'Résultats différents : '+result.differences.join(', ')}))}catch(e){setVerification(v=>({...v,[r.id]:'Vérification impossible · '+String(e)}))}}}>Vérifier avec les instantanés</button>}
 {verification[r.id] && <p role="status">{verification[r.id]}</p>}<pre>{JSON.stringify(r,null,2)}</pre></details>)}
 {hasMore && <button onClick={loadMoreRuns} disabled={loadingRuns}>{loadingRuns?'Chargement…':'Charger les expériences précédentes'}</button>}
 </aside>}
 </>
}
