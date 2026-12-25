import React,{useState} from 'react'
import {Download} from 'lucide-react'

type Entry={id:number;parent:number;title:string}
type Props={book:Entry;volumes:Entry[];chapters:Entry[];current:Entry;writer:number;close:()=>void}
const formats={txt:'TXT',docx:'Word',md:'Markdown',epub:'EPUB'}
export function ExportPanel({book,volumes,chapters,current,writer,close}:Props){
 const first=chapters.find(c=>c.id===current.id)??chapters[0]
 const [scope,setScope]=useState('book')
 const [volume,setVolume]=useState(first?.parent??volumes[0]?.id)
 const [selected,select]=useState(new Set(first?[first.id]:[]))
 const [separate,split]=useState(true)
 const [busy,setBusy]=useState(false)
 const [error,fail]=useState('')
 const groups=volumes.map(v=>({...v,rows:chapters.filter(c=>c.parent===v.id)}))
 const batch=scope==='chapter'&&selected.size>1
 function toggle(rows:Entry[],on:boolean){
  const next=new Set(selected)
  for(const row of rows)on?next.add(row.id):next.delete(row.id)
  select(next)
 }
 async function download(fmt:string){
  setBusy(true);fail('')
  try{
   const id=scope==='volume'?volume:book.id
   const res=await fetch('/api/export/'+id+'/'+fmt,{
    headers:{'X-Writer':String(writer),'Content-Type':'application/json'},
    ...(scope==='chapter'?{method:'POST',body:JSON.stringify({chapters:[...selected],separate})}:{})
   })
   if(res.status===401){window.dispatchEvent(new Event('expired'));return}
   if(!res.ok){
    const data=await res.json().catch(()=>({}))
    throw Error(typeof data.detail==='string'?data.detail:'导出失败，请重试')
   }
   const link=document.createElement('a')
   link.download=decodeURIComponent(res.headers.get('content-disposition')!.split("''")[1])
   link.href=URL.createObjectURL(await res.blob())
   document.body.append(link);link.click();link.remove()
   window.setTimeout(()=>URL.revokeObjectURL(link.href),60000)
   close()
  }catch(e:any){fail(e.message)}
  finally{setBusy(false)}
 }
 return <fieldset className="exportPanel" disabled={busy}>
  <nav className="scope">{[['book','全书'],['volume','单卷'],['chapter','章节']].map(([key,label])=>
   <button key={key} disabled={key==='chapter'&&!chapters.length} className={scope===key?'on':''} onClick={()=>{setScope(key);fail('')}}>{label}</button>)}</nav>
  {scope==='book'?<div className="exportTitle">{book.title}</div>:scope==='volume'?
   <select aria-label="选择分卷" value={volume} onChange={e=>setVolume(+e.target.value)}>
    {volumes.map(v=><option key={v.id} value={v.id}>{v.title}</option>)}
   </select>:<>
    <div className="entry"><small>已选 {selected.size} / {chapters.length} 章</small><i/>
     <button onClick={()=>toggle(chapters,true)}>全选</button>
     <button onClick={()=>select(new Set())}>清空</button></div>
    <div className="chapterPicker">{groups.filter(v=>v.rows.length).map(v=><div key={v.id}>
     <label className="volumeCheck"><input type="checkbox" checked={v.rows.every(c=>selected.has(c.id))}
      ref={el=>{if(el)el.indeterminate=!el.checked&&v.rows.some(c=>selected.has(c.id))}}
      onChange={e=>toggle(v.rows,e.target.checked)}/>{v.title}</label>
     {v.rows.map(c=><label key={c.id}><input type="checkbox" checked={selected.has(c.id)}
      onChange={e=>toggle([c],e.target.checked)}/>{c.title}</label>)}
    </div>)}</div>
    {batch&&<select aria-label="批量导出方式" value={separate?'zip':'merge'} onChange={e=>split(e.target.value==='zip')}>
     <option value="zip">每章一个文件，打包下载 ZIP</option>
     <option value="merge">按目录顺序合成一个文件</option>
    </select>}
   </>}
  <small>{busy?'正在生成文件…':scope==='chapter'&&!selected.size?'请至少选择一章':'选择格式下载'}</small>
  <div className="formatGrid">{Object.entries(formats).map(([key,label])=>
   <button key={key} disabled={scope==='chapter'&&!selected.size} onClick={()=>download(key)}><Download/>{label}</button>)}</div>
  {error&&<div role="alert">{error}</div>}
 </fieldset>
}
