import React,{useEffect,useState} from 'react'
import {ArrowLeft,ArrowRight,BookOpen,Feather,LogOut,PenLine,RefreshCw,Search} from 'lucide-react'
import {useQuestion} from './WriterUI'
import './portal.css'

type Api=(path:string,data?:unknown)=>Promise<any>
type Book={id:number,title:string}
type Shared=Book & {owner:number,name:string,status:'pending'|'approved'|'rejected'|'revoked'|null}
type Grant=Book & {reader:number,name:string,status:'pending'|'approved'}
type Catalog={mine:(Book & {listed:boolean})[],others:Shared[],incoming:Grant[]}
type Contents={title:string,chapters:(Book & {volume:string})[]}

export function Portal({api,name,theme,art}:{api:Api,name:string,theme:React.ReactNode,art:React.ReactNode}){
 const reading=location.pathname==='/read'
 const ask=useQuestion()
 const [pending,setPending]=useState(0)
 useEffect(()=>{
  if(!reading)api('reading/pending').then(setPending).catch(()=>setPending(0))
  const restore=(event:PageTransitionEvent)=>{if(event.persisted)location.reload()}
  window.addEventListener('pageshow',restore)
  return ()=>window.removeEventListener('pageshow',restore)
 },[reading,api])
 async function logout(){
  try{await api('logout',{});location.replace('/')}
  catch(e:any){await ask({title:'退出失败',message:e.message})}
 }
 return <div className="portal">
  <div className="portalTop">
   <a href="/" className="brand" aria-label="ClearWriter 首页"><b><Feather/></b>ClearWriter</a>
   <i/><span>{name}</span>{theme}<button aria-label="退出登录" title="退出登录" onClick={logout}><LogOut/></button>
  </div>
  {reading?<Library api={api}/>:<div className="welcome">
   <div className="welcomeIntro"><small>ClearWriter · 个人空间</small>
    <h1>你好，{name}</h1><div>今天想写点什么，还是读一读别人的故事？</div>{art}
   </div>
   <div className="destinations">
    <a href="/write"><PenLine/><h2>我的写作 <ArrowRight/></h2>继续上次的写作，管理作品与设定</a>
    <a href={pending?'/read?tab=requests':'/read'}><BookOpen/>
     {pending>0&&<strong className="pendingCount">{pending} 条申请待审批</strong>}
     <h2>阅读书库 <ArrowRight/></h2>申请阅读其他作品，管理分享与授权</a>
   </div>
  </div>}
 </div>
}

function Library({api}:{api:Api}){
 const ask=useQuestion()
 const [data,setData]=useState<Catalog>(),[tab,setTab]=useState(new URLSearchParams(location.search).get('tab')==='requests'?2:0),[query,setQuery]=useState('')
 const [error,fail]=useState(''),[busy,setBusy]=useState(false),[selected,select]=useState<Shared>()
 async function refresh(action?:string){
  if(busy)return
  setBusy(true);fail('')
  try{
   if(action)await api('reading/'+action,{})
   setData(await api('reading'))
  }catch(e:any){fail(e.message)}
  finally{setBusy(false)}
 }
 useEffect(()=>{refresh()},[])
 async function toggle(book:Catalog['mine'][number]){
  const close=book.listed
  if(await ask({title:close?'关闭分享':'开放阅读申请',message:close?
   '将清除《'+book.title+'》的所有申请和授权。已读内容无法收回。':
   '所有登录用户都能看到《'+book.title+'》和你的账号名。你同意后，读者可查看全书当前及以后保存的章节。',
   accept:close?'关闭分享':'开放申请',cancel:'取消',danger:close})){
   refresh('listing/'+book.id+'/'+(close?'close':'open'))
  }
 }
 async function decide(item:Grant,action:string){
  if(action==='revoke'&&!await ask({title:'撤销授权',message:'停止向 '+item.name+' 分享《'+item.title+'》？',accept:'撤销',cancel:'取消',danger:true}))return
  refresh('decision/'+item.id+'/'+item.reader+'/'+action)
 }
 if(selected)return <Reader api={api} book={selected} back={()=>{select(undefined);refresh()}}/>
 const pending=data?.incoming.filter(g=>g.status==='pending').length||0
 const matches=data?.others.filter(b=>(b.title+' '+b.name).toLowerCase().includes(query.trim().toLowerCase()))
 return <div className="readingPage">
  <div className="readingHeading"><a href="/"><ArrowLeft/>首页</a><i/>
   <button disabled={busy} onClick={()=>refresh()}><RefreshCw/>刷新</button></div>
  <h1>阅读书库</h1>
  <div className="readingTabs">{['发现作品','我的分享','阅读授权'+(pending?' · '+pending:'')].map((label,n)=>
   <button key={n} aria-pressed={tab===n} onClick={()=>setTab(n)}>{label}</button>)}</div>
  {error&&<div role="alert">{error}</div>}
  {!data&&busy&&'正在加载书库…'}
  {data&&tab===0&&<>
   <label className="bookSearch"><Search/><input type="search" value={query} onChange={e=>setQuery(e.target.value)} placeholder="搜索书名或作者"/></label>
   {!matches?.length&&<div className="readingEmpty">{query?'没有匹配的作品':'暂无其他作者开放的作品。可在「我的分享」中开放自己的作品。'}</div>}
   {matches?.map(b=><div className="libraryRow" key={b.owner+'-'+b.id}>
    <BookOpen/><div><strong>{b.title}</strong><small>{b.name}{b.status==='rejected'?' · 申请未通过':b.status==='revoked'?' · 授权已撤销':''}</small></div>
    {b.status==='approved'?<button className="primary" onClick={()=>select(b)}>开始阅读</button>:
     <button disabled={busy||b.status==='pending'} onClick={()=>refresh('request/'+b.owner+'/'+b.id)}>
      {b.status==='pending'?'等待审批':b.status?'重新申请':'申请阅读'}</button>}
   </div>)}
  </>}
  {data&&tab===1&&<>
   <div className="readingHint">作品默认私密。开放申请只展示书名和账号名，逐人授权后可阅读全部章节，包括后续更新。</div>
   {!data.mine.length&&<div className="readingEmpty">还没有作品，去「我的写作」创建一本吧。</div>}
   {data.mine.map(b=><div className="libraryRow" key={b.id}>
    <PenLine/><div><strong>{b.title}</strong><small>{b.listed?'接受申请中':'仅自己可见'}</small></div>
    <button disabled={busy} onClick={()=>toggle(b)}>{b.listed?'关闭分享':'开放申请'}</button>
   </div>)}
  </>}
  {data&&tab===2&&<>
   <div className="readingHint">同意后，该读者可查看这本书已保存的章节和后续更新。设定和历史版本始终私密。</div>
   {!data.incoming.length&&<div className="readingEmpty">暂无申请或已授权的读者</div>}
   {['pending','approved'].map(status=>data.incoming.filter(g=>g.status===status).map(g=>
    <div className="libraryRow" key={g.id+'-'+g.reader}>
     <div><strong>{g.name}</strong><small>{g.status==='approved'?'已授权':'申请阅读'} · 《{g.title}》</small></div>
     {g.status==='pending'?<>
      <button disabled={busy} onClick={()=>decide(g,'reject')}>拒绝</button>
      <button className="primary" disabled={busy} onClick={()=>decide(g,'approve')}>同意</button>
     </>:<button disabled={busy} onClick={()=>decide(g,'revoke')}>撤销授权</button>}
    </div>))}
  </>}
 </div>
}

function Reader({api,book,back}:{api:Api,book:Shared,back:()=>void}){
 const [toc,setToc]=useState<Contents>(),[index,setIndex]=useState(0)
 const [text,setText]=useState<string[]>(),[error,fail]=useState('')
 const path='reading/book/'+book.owner+'/'+book.id
 const chapter=toc?.chapters[index]
 useEffect(()=>{
  let alive=true
  api(path).then(data=>{if(alive)setToc(data)}).catch(e=>{if(alive)fail(e.message)})
  return ()=>{alive=false}
 },[path])
 useEffect(()=>{
  if(!chapter)return
  let alive=true
  api(path+'?chapter='+chapter.id).then(data=>{if(alive)setText(data.paragraphs)}).catch(e=>{if(alive)fail(e.message)})
  return ()=>{alive=false}
 },[chapter,path])
 function go(n:number){
  if(index===n)return
  setText(undefined);setIndex(n)
  document.querySelector('.portal')?.scrollTo(0,0)
 }
 return <div className="readingPage readerView">
  <div className="readingHeading"><button onClick={back}><ArrowLeft/>返回书库</button><i/><small>只读预览</small></div>
  <h1>{toc?.title??book.title}</h1><small>作者 · {book.name}</small>
  {error?<div role="alert">{error}</div>:!toc?'正在打开目录…':!chapter?<div className="readingEmpty">暂无可读章节</div>:<>
   <select aria-label="章节目录" value={index} onChange={e=>go(Number(e.target.value))}>
    {toc.chapters.map((ch,n)=><option key={ch.id} value={n}>{ch.volume} · {ch.title}</option>)}
   </select>
   <h2>{chapter.title}</h2>
   {!text?'正在加载正文…':text.some(Boolean)?text.map((p,i)=><p key={i}>{p||' '}</p>):'本章暂无正文'}
   <div className="readingHeading"><button disabled={!index} onClick={()=>go(index-1)}>上一章</button><i/>
    {index+1} / {toc.chapters.length}<i/><button disabled={index===toc.chapters.length-1} onClick={()=>go(index+1)}>下一章</button></div>
  </>}
 </div>
}
