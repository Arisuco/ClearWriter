import React,{useState,useRef,useEffect,useLayoutEffect,createContext,useContext} from 'react'
import {Cloud,Settings,Lightbulb,LibraryBig,Trash2,TriangleAlert,Feather,X} from 'lucide-react'

type Question={title:string,message:string,accept?:string,cancel?:string,danger?:boolean}
type Ask=(options:Question)=>Promise<boolean>
const Questions=createContext<Ask|null>(null)
export const useQuestion=()=>useContext(Questions)!

export function Sheet({children,close,label,extra=''}:{children:React.ReactNode,close:()=>void,label:string,extra?:string}){
 const ref=useRef<HTMLDialogElement>(null)
 useLayoutEffect(()=>{
  const el=ref.current!
  el.showModal()
  return ()=>el.close()
 },[])
 return <dialog ref={ref} className={extra} aria-label={label}
   onCancel={e=>{e.preventDefault();close()}}
   onClick={e=>{if(e.target===e.currentTarget)close()}}>
   <div className="box">{children}</div>
 </dialog>
}

export function QuestionsProvider({children}:{children:React.ReactNode}){
 const [queue,set]=useState<(Question&{resolve:(ok:boolean)=>void})[]>([])
 const ask:Ask=options=>new Promise(resolve=>set(q=>[...q,{...options,resolve}]))
 const current=queue[0]
 function answer(result:boolean){
  set(q=>q.slice(1))
  current.resolve(result)
 }
 return <Questions.Provider value={ask}>{children}
 {current&&<Sheet label={current.title} close={()=>answer(false)} extra="question">
  <div className="heading">{current.danger?<TriangleAlert className="warning"/>:<Feather/>}{current.title}<i/>
   <button aria-label="关闭" onClick={()=>answer(false)}><X/></button>
  </div>
  <div className="message">{current.message}</div>
  <div className="answers">
   {current.cancel&&<button onClick={()=>answer(false)}>{current.cancel}</button>}
   <button className={current.danger?'danger':'primary'} onClick={()=>answer(true)}>{current.accept||'知道了'}</button>
  </div>
 </Sheet>}
 </Questions.Provider>
}

const sparks=[
 '零点到了，街灯下多出了一道影子。',
 '便利店的门铃响了，监控里却没有人。',
 '写一封信，只让读者看见最后一句。',
 '把这一幕交给角落里最沉默的人来讲。',
 '如果这句话是谎言，谁会最先察觉？',
 '末班车上，有人叫出了我明天的名字。'
]
export function useDropdown(){
 const [shown,toggle]=useState(false)
 const root=useRef<HTMLDivElement>(null),timer=useRef(0)
 useEffect(()=>{
  if(!shown)return
  const outside=(e:Event)=>{if(!root.current?.contains(e.target as Node))toggle(false)}
  const escape=(e:KeyboardEvent)=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();toggle(false);root.current?.querySelector('button')?.focus()}}
  document.addEventListener('pointerdown',outside)
  document.addEventListener('focusin',outside)
  document.addEventListener('keydown',escape,true)
  return ()=>{
   clearTimeout(timer.current)
   document.removeEventListener('pointerdown',outside)
   document.removeEventListener('focusin',outside)
   document.removeEventListener('keydown',escape,true)
  }
 },[shown])
 return {shown,toggle,anchor:{
  ref:root,
  onPointerEnter:(e:React.PointerEvent)=>{clearTimeout(timer.current);if(e.pointerType==='mouse')toggle(true)},
  onPointerLeave:(e:React.PointerEvent)=>{if(e.pointerType==='mouse')timer.current=window.setTimeout(()=>toggle(false),210)}
 }}
}
export function Avatar({name,admin,open}:{name:string,admin:boolean,open:(page:string)=>void}){
 const [spark,light]=useState(-1)
 const {shown,toggle,anchor}=useDropdown()
 function choose(page:string){toggle(false);open(page)}
 return <div className="profile" {...anchor}>
  <button className="avatar" aria-label="个人菜单" aria-expanded={shown} onClick={()=>toggle(true)}>
    <b>{Array.from(name)[0]?.toUpperCase()}</b>
  </button>
  {shown&&<div className="profileList">
   <div className="identity"><strong>{name}</strong><small>{admin?'管理员':'作者'}</small></div>
   <button onClick={()=>choose('书架')}><LibraryBig/>我的书架</button>
   <button onClick={()=>choose('Google Drive')}><Cloud/>云端备份</button>
   <button onClick={()=>choose('回收站')}><Trash2/>回收站</button>
   <button onClick={()=>choose('账号设置')}><Settings/>账号设置</button>
   <button className={'spark '+(spark>=0?'lit':'')} onClick={()=>light(n=>(n+1)%sparks.length)} title="点亮街灯">
    <Lightbulb/><span aria-live="polite" key={spark}>{spark<0?'街角有盏没亮的灯…':sparks[spark]}</span>
   </button>
  </div>}
 </div>
}
