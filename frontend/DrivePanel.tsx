import React,{useEffect,useState} from 'react'
import {useQuestion} from './WriterUI'
import {Cloud,RefreshCw} from 'lucide-react'

const params=new URLSearchParams(location.search)
export const driveReturn={
 pending:params.has('state')&&(params.has('error')||params.has('code')),
 code:params.get('code'), state:params.get('state')
}
if(driveReturn.pending) history.replaceState(null,'','/write')

type Status={
 configured:boolean;local:boolean;linked:boolean;running:boolean
 minutes:number;email:string;file:string;synced:number;error:string;due:number
}
type Props={api:(path:string,data?:unknown)=>Promise<any>;admin:boolean}
type Backup={id:string;name:string;modifiedTime:string;size:string}
type Preview={titles:string[];book:number;volume:number;chapter:number;note:number;history:number}
const date=(value:number)=>new Date(value*1000).toLocaleString('zh-CN',{hour12:false})

export function DrivePanel({api,admin}:Props){
 const ask=useQuestion()
 const [info,set]=useState<Status>()
 const [error,fail]=useState('')
 const [busy,wait]=useState(false)
 const [restore,choose]=useState<{token:string;files:Backup[]}>()
 const [file,pick]=useState('')
 const [preview,show]=useState<Preview>()
 const [replace,overwrite]=useState(false)
 async function recover(action:'list'|'preview'|'cancel'|'copy'|'replace'){
  if(action==='replace'&&!await ask({title:'替换整个书架？',message:'服务器会先备份当前书稿，再用云端版本替换本账号的全部作品、设定和历史记录。',accept:'替换书架',cancel:'取消',danger:true}))return
  wait(true);fail('')
  try{
   const result=await api('drive/restore',{action,file,token:restore?.token})
   if(action==='list'){
    choose(result);pick(result.files[0].id);show(undefined);overwrite(false)
   }else if(action==='preview')show(result)
   else if(action==='cancel'){choose(undefined);show(undefined)}
   else{
    await ask({title:'书稿已恢复',message:'恢复前的书稿已保存到 data/'+result.backup+'。请刷新其他已打开的写作页面。',accept:'刷新书架'})
    location.reload()
   }
  }catch(e:any){fail(e.message);show(undefined)}
  finally{wait(false)}
 }
 async function run(action:string,data?:unknown){
  wait(true);fail('')
  try{
   const result=await api('drive'+action,data)
   if(action==='/start')location.assign(result.url)
   else set(result)
  }catch(e:any){fail(e.message)}
  finally{wait(false)}
 }
 useEffect(()=>{
  if(driveReturn.pending){
   driveReturn.pending=false
   if(driveReturn.code){run('/finish',{code:driveReturn.code,state:driveReturn.state});return}
   run('').then(()=>fail(params.get('error')==='access_denied'?'Google 未授予访问权限，请确认授权或检查测试用户设置。':'Google 授权未完成，请重新绑定。'))
  }else run('')
 },[])
 useEffect(()=>{
  if(!info?.linked||busy||restore)return
  const timer=window.setInterval(()=>api('drive').then(set).catch(()=>{}),4000)
  return ()=>clearInterval(timer)
 },[info?.linked,busy,restore])
 if(restore)return <div className="drive">
  <b>从云端恢复到服务器</b>
  <small>预览期间暂停上传，最长 10 分钟。只恢复当前账号的书稿。</small>
  <label>选择云端备份
   <select value={file} disabled={busy} onChange={e=>{pick(e.target.value);show(undefined);overwrite(false);fail('')}}>
    {restore.files.map(f=><option key={f.id} value={f.id}>{date(Date.parse(f.modifiedTime)/1000)} · {Math.ceil(Number(f.size)/1024)} KB {f.id===info?.file?'（当前）':''}</option>)}
   </select>
  </label>
  {error&&<div role="alert">{error}</div>}
  {preview?<>
   <div>{preview.book} 部作品 · {preview.volume} 卷 · {preview.chapter} 章<br/>{preview.note} 条设定 · {preview.history} 条历史版本</div>
   <div className="restoreBooks">{preview.titles.map((title,i)=><div key={i}>《{title}》</div>)}</div>
   <label>恢复方式
    <select disabled={busy} value={replace?'replace':'copy'} onChange={e=>overwrite(e.target.value==='replace')}>
     <option value="copy">另存为副本，保留当前作品</option>
     <option value="replace">替换当前账号的整个书架</option>
    </select>
   </label>
   <small>{replace?'现有作品和历史将被替换，服务器会先保存一份本地 ZIP。':'新增作品名会带有「云端副本」后缀。'}下次自动上传会备份恢复后的书架。</small>
   <button disabled={busy} className="primary" onClick={()=>recover(replace?'replace':'copy')}>{replace?'确认替换书架':'恢复为副本'}</button>
  </>:<button className="primary" disabled={busy} onClick={()=>recover('preview')}>预览备份</button>}
  <button disabled={busy} onClick={()=>recover('cancel')}>取消恢复</button>
  {busy&&<small>正在处理，请保持页面打开…</small>}
 </div>
 const disabled=busy||info?.running
 return <div className="drive">
  <div className="driveHead"><Cloud/>{info?.linked?info.email:'书架云端备份'}</div>
  <small>自动备份当前账号的作品、设定和历史版本。可手动从云端恢复到服务器。</small>
  {error&&<div role="alert">{error}</div>}
  {!info&&!busy&&<button onClick={()=>run('')}>重新加载</button>}
  {info&&!info.configured&&(info.local&&admin?<div className="setupDrive">
   <b>首次设置</b>
   <div>1. 在 Google Cloud 项目中 <a href="https://console.cloud.google.com/apis/library/drive.googleapis.com" target="_blank" rel="noreferrer">启用 Drive API</a>。</div>
   <div>2. 配置 <a href="https://console.cloud.google.com/auth/audience" target="_blank" rel="noreferrer">受众和测试用户</a>，创建 <a href="https://console.cloud.google.com/auth/clients" target="_blank" rel="noreferrer">桌面应用客户端</a>，下载 JSON。</div>
   <div>3. 选择下载的客户端文件。</div>
   <input type="file" aria-label="Google 客户端 JSON" accept=".json" disabled={busy} onChange={async e=>{
    const file=e.target.files?.[0];e.target.value=''
    if(!file)return
    try{await run('/config',JSON.parse(await file.text()))}
    catch{fail('无法读取 JSON 文件')}
   }}/>
  </div>:<div>请管理员在电脑本机配置 Google 客户端。</div>)}
  {info?.linked&&<>
   <label>自动同步
    <select value={info.minutes} disabled={disabled} onChange={e=>run('/interval',{minutes:Number(e.target.value)})}>
    {[[15,'每 15 分钟'],[30,'每 30 分钟'],[60,'每小时'],[360,'每 6 小时'],[1440,'每天'],[0,'仅手动']].map(([n,label])=><option key={n} value={n}>{label}</option>)}
    </select>
   </label>
   <div>上次上传　{info.synced?date(info.synced):'暂无记录'}</div>
   {info.error&&<div role="alert">{info.error}</div>}
   {info.minutes>0&&<small>{info.due>Date.now()/1000?'下次检查　'+date(info.due):'等待后台任务'} · 仅在内容变化时自动上传</small>}
   <button disabled={disabled} className="primary" onClick={()=>run('/sync',{})}><RefreshCw/>{info.running?'同步中…':'立即同步'}</button>
   <button disabled={disabled} onClick={()=>recover('list')}>从云端恢复到服务器</button>
   {info.file&&<a href={'https://drive.google.com/open?id='+encodeURIComponent(info.file)} target="_blank" rel="noreferrer">在 Google Drive 查看备份 ↗</a>}
  </>}
  {info?.configured&&(info.local?<form onSubmit={e=>{
   e.preventDefault()
   run('/start',{email:String(new FormData(e.currentTarget).get('email')??'').trim()})
  }}>
   <label>Google 账号邮箱（选填）
    <input type="email" name="email" autoComplete="email" maxLength={254} placeholder="name@gmail.com" defaultValue={info.email??''}/>
   </label>
   <small>若选择账号时卡住，填写浏览器中已登录的 Google 邮箱再继续。</small>
   <button disabled={disabled} className={info.linked?'':'primary'}>{info.linked?'重新绑定':'绑定 Google Drive'}</button>
  </form>:<small>请在服务电脑打开 127.0.0.1:8765 进行授权。</small>)}
  {info?.linked&&<button disabled={disabled} onClick={async()=>{if(await ask({title:'解除 Google Drive 绑定？',message:'将停止同步并移除本机授权凭据，云端文件会保留。',accept:'解除绑定',cancel:'取消',danger:true}))run('/unlink',{})}}>解除绑定</button>}
  {busy&&<small>正在处理…</small>}
 </div>
}
