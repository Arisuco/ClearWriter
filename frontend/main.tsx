import React,{useState as state,useRef,useEffect} from 'react'
import {createRoot} from 'react-dom/client'
import {useEditor,EditorContent} from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import {EditorState} from '@tiptap/pm/state'
import {Feather,ChevronDown,ChevronRight,BookOpen,Plus,PanelLeft,History,Download,Maximize,Minimize,CheckCheck,Undo2,Redo2,Bold,Italic,Strikethrough,Underline,Settings2,FileText,FolderPlus,NotebookPen,ListTree,LibraryBig,X,SquarePen,Search,BookPlus,Palette,Check} from 'lucide-react'
import './style.css'
import {ExportPanel} from './ExportPanel'
import {Avatar,QuestionsProvider,Sheet,useQuestion,useDropdown} from './WriterUI'
import {CircleUserRound,Trash2,RotateCcw,PenLine} from 'lucide-react'
import {DrivePanel,driveReturn} from './DrivePanel'
import {Portal} from './Portal'
import {House} from 'lucide-react'

type User={id:number,name:string,admin:boolean}
const networkNames={lan:'局域网',radmin:'Radmin VPN'}
type NetworkKind=keyof typeof networkNames
type NetworkOptions=Record<NetworkKind,boolean>
type NetworkInfo={addresses:{kind:NetworkKind,url:string}[],local:boolean,options:NetworkOptions}

function NetworkPanel(){
 const [info,setInfo]=state<NetworkInfo>(),[options,setOptions]=state<NetworkOptions>()
 const [message,setMessage]=state(''),[pending,setPending]=state(false)
 useEffect(()=>{
  api('network').then(data=>{setInfo(data);setOptions(data.options)}).catch(e=>setMessage(e.message))
 },[])
 async function copy(url:string){
  try{await navigator.clipboard.writeText(url);setMessage('已复制 '+url)}
  catch{setMessage('浏览器无法自动复制，请选中地址手动复制')}
 }
 async function save(){
  setPending(true)
  try{
   const saved=await api('network',options)
   setInfo(old=>old&&{...old,options:saved})
   setMessage('已保存。请重启 ClearWriter 服务使设置生效。')
  }catch(e:any){setMessage(e.message)}finally{setPending(false)}
 }
 return <details className="network">
  <summary>网络访问</summary>
  {info&&options?<div className="networkBody">
   {info.addresses.length===0&&<span>当前仅监听本机地址</span>}
   {info.addresses.map(({kind,url})=><div key={url}>
    <span>{networkNames[kind]} · 正在监听<br/><code>{url}</code></span>
    <button onClick={()=>copy(url)} aria-label={'复制'+networkNames[kind]+'地址'}>复制</button>
   </div>)}
   {info.local?<><span>下次启动时启用</span>
    {(Object.keys(networkNames) as NetworkKind[]).map(kind=><label key={kind}>
     <input type="checkbox" checked={options[kind]} disabled={pending}
      onChange={e=>{setOptions({...options,[kind]:e.target.checked});setMessage('')}}/>
     {networkNames[kind]}
    </label>)}
    <button disabled={pending||options.lan===info.options.lan&&options.radmin===info.options.radmin}
     onClick={save}>{pending?'保存中…':'保存网络设置'}</button>
    <span>重启服务后生效。仅在可信网络启用，防火墙需单独配置。</span>
   </>:<span>请在服务器本机打开 http://127.0.0.1:8765 修改设置。</span>}
  </div>:!message&&'正在读取…'}
  <div role="status">{message}</div>
 </details>
}
let writer=''
function Credentials({mode,done}:{mode:string,done:(u:User)=>void}){
 const [error,fail]=state(''),[pending,setPending]=state(false)
 const label=({login:'登录',register:'注册并登录',setup:'创建管理员',users:'创建账号',password:'修改密码'} as Record<string,string>)[mode]
 return <form onSubmit={async e=>{
  e.preventDefault()
  const data=Object.fromEntries(new FormData(e.currentTarget))
  if(mode!=='login'&&data.password!==data.confirm){fail('两次输入的密码不一致');return}
  setPending(true);fail('')
  try{done(await api(mode,data))}catch(e:any){fail(e.message)}finally{setPending(false)}
 }}>
 {mode==='password'?<input type="password" name="current" placeholder="当前密码" autoComplete="current-password" required/>:
 <input name="name" placeholder="账号名" maxLength={40} autoComplete="username" required/>}
 <input type="password" name="password" placeholder={mode==='login'?'密码':'新密码（至少 8 个字符）'} autoComplete={mode==='login'?'current-password':'new-password'} minLength={8} maxLength={256} required/>
 {mode!=='login'&&<input type="password" name="confirm" placeholder="再次输入新密码" autoComplete="new-password" required/>}
 {error&&<div role="alert">{error}</div>}<button disabled={pending} className="primary">{pending?'请稍候…':label}</button>
 </form>
}
const themes={day:'暖灰',sage:'浅绿',sky:'浅蓝',night:'夜间模式'}
type Theme=keyof typeof themes
// Map monochrome pixels to ink and paper tones, preserving the original alpha.
const artTones:Record<Theme,[string,string]>={
 day:['#777570','#ebe9e3'],
 sage:['#708279','#e8efe6'],
 sky:['#718393','#e7eef4'],
 night:['#1b1c1e','#858584']
}
function WriterArt({theme}:{theme:Theme}){
 const channel=(index:number)=>artTones[theme].map(hex=>parseInt(hex.slice(index,index+2),16)/255).join(' ')
 const id='ink-'+theme
 return <>
  <svg aria-hidden="true" style={{position:'absolute',width:0,height:0}}>
   <defs><filter id={id} colorInterpolationFilters="sRGB">
    <feComponentTransfer>
     <feFuncR type="table" tableValues={channel(1)}/>
     <feFuncG type="table" tableValues={channel(3)}/>
     <feFuncB type="table" tableValues={channel(5)}/>
    </feComponentTransfer>
   </filter></defs>
  </svg>
  <img className="writerArt" src="/writer-chibi.png" alt="" draggable={false} style={{filter:'url(#'+id+')'}}/>
 </>
}
const themeKeys=Object.keys(themes) as Theme[]
function ThemeMenu({theme,setTheme}:{theme:Theme,setTheme:(key:Theme)=>void}){
 const {shown,toggle,anchor}=useDropdown()
 return <div className="themeMenu" {...anchor}>
  <button className="themeTrigger" aria-label={'切换主题，当前为'+themes[theme]} aria-expanded={shown}
   onClick={e=>toggle(e.detail&&matchMedia('(hover:hover)').matches?true:!shown)}>
   <Palette/>
  </button>
  {shown&&<div className="themeOptions" role="group" aria-label="切换主题">
   {themeKeys.map(key=><button key={key} aria-pressed={theme===key} onClick={()=>{
    setTheme(key);toggle(false);anchor.ref.current?.querySelector('button')?.focus({preventScroll:true})
   }}>
    <span className={'swatch '+key}>Aa</span>{themes[key]}<i/>{theme===key&&<Check/>}
   </button>)}
  </div>}
 </div>
}
function savedTheme():Theme{
 const key=localStorage.getItem('cw-theme') as Theme
 return themeKeys.includes(key)?key:'day'
}
function Access(){
 const [signup,setSignup]=state(false)
 const [info,set]=state<{user:User|null,local:boolean,setup:boolean}>(),[failed,fail]=state(false)
 useEffect(()=>{
  const refresh=()=>{writer='';setSignup(false);set({user:null,local:false,setup:false})}
  window.addEventListener('expired',refresh)
  api('account').then(data=>{writer=String(data.user?.id??'');set(data)}).catch(()=>fail(true))
  return ()=>window.removeEventListener('expired',refresh)
 },[])
 if(info?.user)return <App key={info.user.id} user={info.user}/>
 return <div className={'app lock '+savedTheme()}><div className="box">
 <div className="brand"><b><Feather/></b>ClearWriter</div>
 {!info?(failed?<button onClick={()=>location.reload()}>连接失败，点击重试</button>:'正在连接…'):
 info.setup&&!info.local?<>请先在电脑本机创建管理员账号。<button onClick={()=>location.reload()}>刷新</button></>:
 <><h3>{info.setup?'设置管理员账号':signup?'注册普通账号':'登录你的书架'}</h3>
 {info.setup&&<p>已有作品和历史版本将归入此账号。</p>}
 {signup&&<p>注册后将自动登录，进入你的独立书架。</p>}
 <Credentials key={String(signup)} mode={info.setup?'setup':signup?'register':'login'} done={user=>{writer=String(user.id);set({...info,user,setup:false})}}/>
 {!info.setup&&<button className="authSwitch" onClick={()=>setSignup(!signup)}>
  {signup?'已有账号？返回登录':'没有账号？注册普通账号'}
 </button>}</>}
 </div></div>
}

type Recycled={id:number,title:string,kind:string,book?:string,volume?:string}
type Item={id:number,parent:number,kind:string,title:string,size:number,body:any,version:number}
async function api(path:string,data?:any,method='POST'){
 const headers:Record<string,string>={}
 if(writer)headers['X-Writer']=writer
 if(data)headers['Content-Type']='application/json'
 const r=await fetch('/api/'+path,{headers,method:data?method:'GET',body:data?JSON.stringify(data):undefined})
 if(r.status===401){window.dispatchEvent(new Event('expired'));throw Error('请重新登录')}
 if(!r.ok){
  const detail=(await r.json().catch(()=>({}))).detail
  throw Error(typeof detail==='string'?detail:r.status===409?'版本冲突，请复制草稿后重新加载':'操作失败，请重试')
 }
 return r.json()
}
const plain=(body:any)=>body.content.map((p:any)=>p.content?.map((t:any)=>t.text??'\n').join('')??'').join('\n')
const names:any={book:'作品',volume:'分卷',chapter:'章节',note:'设定'}
const mobile=()=>window.innerWidth<800
function App({user}:{user:User}){
 const [theme,setTheme]=state<Theme>(savedTheme)
 useEffect(()=>{localStorage.setItem('cw-theme',theme)},[theme])
 return <div className={'app '+theme}><QuestionsProvider>
  {location.pathname==='/write'||driveReturn.pending
   ?<Workspace user={user} theme={theme} setTheme={setTheme}/>
   :<Portal api={api} name={user.name} theme={<ThemeMenu theme={theme} setTheme={setTheme}/>} art={<WriterArt theme={theme}/>}/>}
 </QuestionsProvider></div>
}
function Workspace({user,theme,setTheme}:{user:User,theme:Theme,setTheme:(v:Theme)=>void}){
 const ask=useQuestion()
 const [trash,setTrash]=state<Recycled[]>([])
 const [ready,setReady]=state(false)
 const prefix=user.admin?'':'writer:'+user.id+':'
 useEffect(()=>()=>clearTimeout(timer.current),[])
 useEffect(()=>{
  const media=matchMedia('(max-width:799px)')
  const resize=()=>hide(media.matches)
  const viewport=window.visualViewport
  const fit=()=>{
   document.documentElement.style.setProperty('--screen',(viewport?.height??innerHeight)+'px')
   document.documentElement.style.setProperty('--top',(viewport?.offsetTop??0)+'px')
  }
  fit()
  viewport?.addEventListener('resize',fit)
  viewport?.addEventListener('scroll',fit)
  media.addEventListener('change',resize)
  const flush=()=>{if(document.hidden)save()}
  document.addEventListener('visibilitychange',flush)
  return ()=>{
   viewport?.removeEventListener('resize',fit)
   viewport?.removeEventListener('scroll',fit)
   media.removeEventListener('change',resize)
   document.removeEventListener('visibilitychange',flush)
  }
 },[])
 const [tree,setTree]=state<Item[]>([]),[doc,setDoc]=state<Item>(),[modal,show]=state(''),[hidden,hide]=state(mobile),[focus,zoom]=state(false),[notes,tab]=state(false),[fold,toggle]=state<number[]>([]),[status,msg]=state('已保存'),[size,count]=state(0),[versions,history]=state<any[]>([]),[font,scale]=state(18),[target,setTarget]=state(0),[query,search]=state('')
 const active=useRef<Item|null>(null),dirty=useRef(false),timer=useRef(0),saving=useRef<Promise<boolean>|null>(null),busy=useRef(false)
 const editor=useEditor({extensions:[StarterKit.configure({heading:false,bulletList:false,orderedList:false,listItem:false,blockquote:false,codeBlock:false,horizontalRule:false,link:false,code:false})],onUpdate:({editor})=>change({body:editor.getJSON()})})
 const find=(id?:number)=>tree.find(i=>i.id===id)
 const volume=doc?.kind==='volume'?find(doc.id):find(doc?.parent),book=doc?.kind==='note'?volume:find(volume?.parent)
 const volumes=tree.filter(i=>i.parent===book?.id&&i.kind==='volume')
 const chapters=tree.filter(i=>volumes.some(v=>v.id===i.parent))
 const draftKey=(id:number)=>prefix+'clearwriter:'+id
 useEffect(()=>{
  if(!hidden&&!focus)document.querySelector('aside section .selected')?.scrollIntoView({block:'nearest'})
 },[doc?.id,hidden,focus,notes,ready])
 function change(patch:Partial<Item>){
  if(!active.current)return
  const d=active.current={...active.current,...patch}
  dirty.current=true
  setDoc(d)
  count(plain(d.body).replace(/\s/g,'').length)
  msg('待保存')
  try{localStorage.setItem(draftKey(d.id),JSON.stringify(d))}catch{msg('本地缓存失败')}
  clearTimeout(timer.current)
  timer.current=window.setTimeout(save,850)
 }
 async function save():Promise<boolean>{
  if(saving.current)return saving.current
  if(!dirty.current)return true
  saving.current=(async()=>{
   try{
    while(dirty.current){
     const d=active.current!
     if(!d.title.trim())throw Error('请填写标题')
     msg('保存中…')
     const version=await api('item/'+d.id,d,'PUT')
     dirty.current=active.current!==d
     active.current!.version=version
     if(dirty.current)localStorage.setItem(draftKey(d.id),JSON.stringify(active.current))
     else localStorage.removeItem(draftKey(d.id))
     setTree(t=>t.map(i=>i.id===d.id?{...i,title:d.title,size:plain(d.body).replace(/\s/g,'').length}:i))
    }
    msg('已保存')
    return true
   }catch(e:any){msg(e.message);return false}
  })()
  const ok=await saving.current
  saving.current=null
  return ok
 }
 async function run(action:()=>Promise<void>){
  if(busy.current)return
  busy.current=true
  editor?.setEditable(false,false)
  try{if(await save())await action();else show('')}
  catch(e:any){if(e.message!=='请重新登录')await ask({title:'操作未完成',message:e.message})}
  finally{busy.current=false;editor?.setEditable(true,false)}
 }
 async function load(id:number){
  const d=await api('item/'+id)
  if(d.kind==='volume'){
   active.current=null;setDoc(d);tab(false);zoom(false);hide(mobile())
   editor!.commands.clearContent(false);count(0);show(driveReturn.pending?'Google Drive':'')
   localStorage.setItem(prefix+'last',String(id))
   return
  }
  const raw=localStorage.getItem(draftKey(id))
  active.current=d;setDoc(d);msg('已保存')
  if(raw){
   const copy=JSON.parse(raw)
   if(await ask({title:'发现未同步草稿',message:'「'+d.title+'」在这台设备上有一份未同步的草稿。选择要继续编辑的版本。',accept:'载入草稿',cancel:'查看服务器版本'}))change(copy)
  }
  const current=active.current!
  editor!.commands.setContent(current.body,{emitUpdate:false})
  const {doc:content,plugins}=editor!.state
  editor!.view.updateState(EditorState.create({doc:content,plugins}))
  count(plain(current.body).replace(/\s/g,'').length)
  tab(d.kind==='note');show(driveReturn.pending?'Google Drive':'');search('')
  toggle(f=>f.filter(n=>n!==d.parent))
  localStorage.setItem(prefix+'last',String(id))
  if(mobile())hide(true)
  document.querySelector('main')?.scrollTo(0,0)
 }
 useEffect(()=>{
  if(!editor)return
  run(async()=>{
   const list:Item[]=await api('tree');setTree(list)
   if(list.length){
    const last=list.find(i=>i.id===Number(localStorage.getItem(prefix+'last')))
    const fallback=list.filter(i=>i.kind==='chapter')[2]??list.find(i=>i.kind==='chapter')??list.find(i=>i.kind==='volume')!
    await load(last?.kind==='volume'?bookStart(list,last.parent):last&&['chapter','note'].includes(last.kind)?last.id:fallback.id)
   }
   else if(driveReturn.pending)show('Google Drive')
   setReady(true)
  })
  const warn=(e:BeforeUnloadEvent)=>{if(dirty.current)e.preventDefault()}
  const key=(e:KeyboardEvent)=>{if(e.key==='Escape'&&!document.querySelector('dialog[open]'))zoom(false);if(e.ctrlKey&&e.key==='s'){e.preventDefault();save()}}
  window.addEventListener('beforeunload',warn);window.addEventListener('keydown',key)
  return ()=>{window.removeEventListener('beforeunload',warn);window.removeEventListener('keydown',key)}
 },[editor])
 function openTrash(){run(async()=>{setTrash(await api('trash'));show('回收站')})}
 function bookStart(list:Item[],id:number){
  const vols=list.filter(i=>i.kind==='volume'&&i.parent===id)
  return (list.find(i=>i.kind==='chapter'&&vols.some(v=>v.id===i.parent))??vols[0]).id
 }
 async function manage(b:Recycled,action:'trash'|'restore'|'purge'){
  const chapter=b.kind==='chapter'
  const label=chapter?'章节「'+(b.id===doc?.id?doc.title:b.title)+'」':'作品《'+b.title+'》'
  const content=chapter?'正文和历史版本':'全部卷章、设定及历史版本（含已删除章节）'
  if(action==='trash'&&!await ask({title:'移入回收站？',message:label+'的'+content+'将一起移入回收站，之后可以恢复。',accept:'移入回收站',cancel:'取消'}))return
  if(action==='purge'&&!await ask({title:'永久删除？',message:'将从服务器永久删除'+label+'的'+content+'。此操作无法撤销。',accept:'永久删除',cancel:'取消',danger:true}))return
  run(async()=>{
   await api((chapter?'chapters/':'books/')+b.id+'/'+action,{})
   if(action==='purge'){setTrash(await api('trash'));return}
   const list:Item[]=await api('tree')
   setTree(list)
   if(action==='restore'){
    await load(chapter?b.id:bookStart(list,b.id))
   }else if(!list.some(i=>i.id===doc?.id)){
    if(chapter&&doc&&book){
     const order=volumes.flatMap(v=>chapters.filter(ch=>ch.parent===v.id))
     const index=order.findIndex(i=>i.id===b.id)
     const adjacent=[...order.slice(index+1),...order.slice(0,index).reverse()].find(i=>list.some(r=>r.id===i.id))
     await load(adjacent?.id??doc.parent)
     return
    }
    const next=list.find(i=>i.kind==='chapter')??list.find(i=>i.kind==='volume')
    if(next)await load(next.id)
    else{
     active.current=null;setDoc(undefined);tab(false);zoom(false);hide(mobile())
     editor!.commands.clearContent(false);localStorage.removeItem(prefix+'last')
     show('')
    }
   }
  })
 }
 if(!ready||!editor)return <center>正在打开书稿…</center>
 function create(kind:string,parent?:number){setTarget(parent||0);show(kind)}
 function open(i:Item){return <button className={'row '+(i.id===doc?.id?'selected':'')} key={i.id} onClick={()=>run(()=>load(i.id))}>{i.id===doc?.id?<PenLine/>:<FileText/>}<span>{i.title}</span></button>}
 function tool(label:string,icon:React.ReactNode,onClick:()=>void){return <button title={label} aria-label={label} onClick={onClick}>{icon}</button>}
 const format=(cmd:string)=>()=>{(editor!.chain().focus() as any)[cmd]().run()}
 return <div className={'workspace '+(focus?'focus':'')}>
 {!doc||!book?<div className="emptyShelf">
 <LibraryBig/><h2>书架为空</h2>
 <button onClick={()=>location.assign('/')}><House/>返回首页</button>
 <button className="primary" onClick={()=>create('book')}><BookPlus/>新建作品</button>
 <button onClick={openTrash}><Trash2/>回收站</button>
 <button onClick={()=>show('账号设置')}><CircleUserRound/>账号设置与云端备份</button>
 </div>:<>
 {!hidden&&!focus&&<button className="shade" aria-label="收起目录" onClick={()=>hide(true)}/>}
 {!hidden&&!focus&&<aside>
 <div className="brand"><b><Feather/></b>ClearWriter<i/>{tool('返回首页',<House/>,()=>run(async()=>location.assign('/')))}{mobile()&&tool('关闭侧栏',<X/>,()=>hide(true))}</div>
 <button className="book" onClick={()=>show('书架')}><BookOpen/><span>{book.title}</span><ChevronDown/></button>
 <nav><button className={!notes?'on':''} onClick={()=>tab(false)}><ListTree/>目录</button><button className={notes?'on':''} onClick={()=>tab(true)}><NotebookPen/>设定</button></nav>
 <div className="actions"><small>{notes?'作品设定':'共 '+chapters.length+' 章'}</small><i/>{tool('搜索',<Search/>,()=>show('搜索'))}{!notes&&tool('新建分卷',<FolderPlus/>,()=>create('volume',book.id))}{tool('新建',<Plus/>,()=>notes?create('note',book.id):create('chapter',doc.kind==='chapter'?volume?.id:volumes[0]?.id))}</div>
 <section>{notes?tree.filter(i=>i.parent===book.id&&i.kind==='note').map(open):volumes.map(v=><React.Fragment key={v.id}>
 <div className="vol"><button onClick={()=>toggle(f=>f.includes(v.id)?f.filter(n=>n!==v.id):[...f,v.id])}>{fold.includes(v.id)?<ChevronRight/>:<ChevronDown/>}<span>{v.title}</span></button>
 {tool('重命名',<SquarePen/>,()=>create('修改名称',v.id))}{tool('新建章节',<Plus/>,()=>create('chapter',v.id))}</div>
 {!fold.includes(v.id)&&chapters.filter(i=>i.parent===v.id).map(ch=><div className="chapterRow" key={ch.id}>
 {open(ch)}{tool('删除章节「'+ch.title+'」',<Trash2/>,()=>manage(ch,'trash'))}</div>)}</React.Fragment>)}</section>
 </aside>}
 <article>
 <header>{!focus&&tool('切换侧栏',<PanelLeft/>,()=>hide(!hidden))}<em/><div className="crumb"><span>{book.title}</span><ChevronRight/><span>{doc.kind==='note'?'设定':volume?.title}</span></div><i/>
 {doc.kind!=='volume'&&<button className="save" onClick={save}>{status==='已保存'&&<CheckCheck/>}{status}</button>}
 {doc.kind!=='volume'&&tool('历史版本',<History/>,()=>run(async()=>{history(await api('history/'+doc.id));show('历史版本')}))}
 {tool('专注模式',focus?<Minimize/>:<Maximize/>,()=>zoom(!focus))}
 <button className="primary" aria-label="导出书稿" onClick={()=>run(async()=>show('导出书稿'))}><Download/><span>导出</span></button>
 <ThemeMenu theme={theme} setTheme={setTheme}/>
 <Avatar name={user.name} admin={user.admin} open={page=>page==='回收站'?openTrash():run(async()=>show(page))}/>
 </header>
 {doc.kind==='volume'?<div className="emptyShelf">
 <BookOpen/><h2>还没有章节</h2>
 <button className="primary" onClick={()=>create('chapter',doc.id)}><Plus/>新建章节</button>
 <button onClick={openTrash}><Trash2/>回收站</button>
 </div>:<>
 {!focus&&<div className="tools">{tool('撤销',<Undo2/>,format('undo'))}{tool('重做',<Redo2/>,format('redo'))}<em/>
 {tool('加粗',<Bold/>,format('toggleBold'))}{tool('斜体',<Italic/>,format('toggleItalic'))}{tool('下划线',<Underline/>,format('toggleUnderline'))}{tool('删除线',<Strikethrough/>,format('toggleStrike'))}<em/>
 {tool('排版设置',<Settings2/>,()=>show('排版设置'))}</div>}
 <div className="editorFrame"><main><div className="paper" style={{fontSize:font}}>
 <input className="title" aria-label={doc.kind==='chapter'?'章节标题':'设定标题'} value={doc.title} maxLength={200} onChange={e=>{if(!busy.current)change({title:e.target.value})}}/>
 <EditorContent editor={editor}/></div>
 <WriterArt theme={theme}/>
 </main></div>
 <footer>{doc.kind==='chapter'?'本章':'设定'} {size.toLocaleString()} 字<em/>全书 {(chapters.reduce((s,i)=>s+(i.id===doc.id?size:i.size),0)).toLocaleString()} 字<i/>预计阅读 {Math.ceil(size/400)} 分钟</footer></>}
 </article>
 </>}
 {modal&&<Sheet key={modal} label={names[modal]?'新建'+names[modal]:modal} close={()=>show('')}>
 <div className="heading">{names[modal]?'新建'+names[modal]:modal}<i/>{tool('关闭',<X/>,()=>show(''))}</div>
 {modal==='书架'?<>
 {tree.filter(i=>i.kind==='book').map(b=><div className="entry shelfRow" key={b.id}>
 <button title={b.title} onClick={()=>run(()=>load(bookStart(tree,b.id)))}><LibraryBig/><span>{b.title}</span></button>
 {tool('重命名',<SquarePen/>,()=>create('修改名称',b.id))}
 {tool('删除《'+b.title+'》',<Trash2/>,()=>manage(b,'trash'))}</div>)}
 <div className="entry shelfActions"><button onClick={openTrash}><Trash2/>回收站</button><button className="primary" onClick={()=>create('book')}><BookPlus/>新建作品</button></div></>
 :modal==='回收站'?<>
 {!trash.length&&<small>回收站为空</small>}
 {trash.map(b=><div className="entry shelfRow" key={b.id}><span title={b.title}>{b.title}<small>{b.kind==='chapter'?'章节 · '+b.book+' / '+b.volume:'作品'}</small></span>
 <button onClick={()=>manage(b,'restore')}><RotateCcw/>恢复</button>
 <button onClick={()=>manage(b,'purge')}>永久删除</button></div>)}
 <button className="primary" onClick={()=>show(book?'书架':'')}>返回书架</button></>
 :modal==='账号设置'?<div className="account">
 <strong>{user.name} · {user.admin?'管理员':'作者'}</strong>
 <button onClick={()=>run(async()=>location.assign('/'))}><House/>返回首页</button>
 {user.admin&&<NetworkPanel/>}
 <button onClick={()=>show('Google Drive')}>Google Drive 云端备份</button>
 {user.admin&&<button onClick={()=>show('创建账号')}>创建账号</button>}
 <button onClick={()=>show('修改密码')}>修改密码</button>
 <button onClick={()=>run(async()=>{await api('logout',{});location.replace('/')})}>退出登录</button>
 </div>
 :modal==='Google Drive'?<DrivePanel api={api} admin={user.admin}/>
 :modal==='创建账号'||modal==='修改密码'?<Credentials mode={modal==='创建账号'?'users':'password'} done={async()=>{await ask({title:modal==='创建账号'?'账号已创建':'密码已修改',message:modal==='创建账号'?'新账号可以登录独立书架了。':'其他设备需要使用新密码重新登录。'});show('账号设置')}}/>
 :modal==='搜索'?<><input placeholder="搜索章节或设定标题" value={query} onChange={e=>search(e.target.value)}/>{[...chapters,...tree.filter(i=>i.kind==='note'&&i.parent===book.id)].filter(i=>i.title.includes(query)).map(open)}</>
 :modal==='排版设置'?<>正文字号　{font}px<input type="range" min="14" max="30" value={font} onChange={e=>scale(+e.target.value)}/></>
 :modal==='导出书稿'&&book&&doc?<ExportPanel book={book} volumes={volumes} chapters={chapters} current={doc} writer={user.id} close={()=>show('')}/>
 :modal==='历史版本'?<>{!versions.length&&'暂无历史版本'}{versions.map(v=><details key={v.id}><summary>{v.time}　{v.title}</summary><pre>{plain(v.body)}</pre><button className="primary" onClick={()=>{editor.commands.setContent(v.body,{emitUpdate:false});change({title:v.title,body:v.body});show('');save()}}>恢复此版本</button></details>)}</>
 :modal&&<form key={modal+target} onSubmit={e=>{
 e.preventDefault();const title=String(new FormData(e.currentTarget).get('title')).trim()
 if(title)run(async()=>{
 let id
 if(modal==='修改名称'){const old=await api('item/'+target);await api('item/'+target,{...old,title},'PUT')}
 else id=await api('item',{kind:modal,title,parent:target||null})
 setTree(await api('tree'));show('')
 if(id&&modal!=='volume')await load(id)
 })
 }}><input autoFocus required maxLength={200} name="title" placeholder="输入名称" defaultValue={modal==='修改名称'?find(target)?.title:''}/><button className="primary">确定</button></form>}
 </Sheet>}
 </div>
}
createRoot(document.getElementById('root')!).render(<Access/>)
