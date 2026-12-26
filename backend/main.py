from pathlib import Path
from datetime import datetime
from io import BytesIO
import re
from zipfile import ZipFile, ZIP_DEFLATED
from .epub import write_epub
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import (create_engine, event, MetaData, Table, Column, Integer,
                        String, ForeignKey, JSON, select, insert, update)
from docx import Document
from .accounts import install
from .reading import reading_tables, install_reading, unlist
from fastapi.responses import FileResponse
from .drive import install_drive
from .shelf import shelf_state, high_water, visible, branch, remove_rows
from fastapi import Request, Depends
from threading import Lock

root = Path(__file__).resolve().parents[1]
(root / "data").mkdir(exist_ok=True)
db = create_engine("sqlite:///" + str(root / "data/clearwriter.db"))

@event.listens_for(db, "connect")
def setup(conn, _):
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")

meta = MetaData()
listings, grants = reading_tables(meta)
shelf_state(meta)
items = Table("items", meta,
    Column("id", Integer, primary_key=True),
    Column("parent", ForeignKey("items.id"), index=True),
    Column("kind", String), Column("title", String),
    Column("body", JSON), Column("size", Integer), Column("version", Integer))
history = Table("history", meta,
    Column("id", Integer, primary_key=True),
    Column("item", ForeignKey("items.id"), index=True),
    Column("title", String), Column("body", JSON), Column("time", String))
c = items.c
app = FastAPI()
install(app, db)

def paragraphs(body):
    for block in body.get("content", []):
        yield "".join(t.get("text", "\n") for t in block.get("content", []))

def add(conn, kind, title, parent=None, text=""):
    body = {"type":"doc", "content":[{"type":"paragraph", "content":
        [{"type":"text","text":line}] if line else []} for line in text.split("\n")]}
    return conn.execute(insert(items).values(id=high_water(conn,items)+1, kind=kind, parent=parent, title=title,
        body=body, size=len("".join(text.split())), version=1)).inserted_primary_key[0]

with db.begin() as conn:
    meta.create_all(conn)
    if not high_water(conn,items):
        book = add(conn,"book","雾隐山河")
        v = add(conn,"volume","第一卷　山雨欲来",book)
        add(conn,"chapter","第一章　渡口",v,"沈砚第一次听见那口钟，是在离家十年的春天。\n渡口已经换了主人，只有系船的石桩还在。")
        add(conn,"chapter","第二章　故人归",v,"茶铺的门半掩着。阿青从柜台后抬起头，仿佛他只是出门买了一趟酒。")
        add(conn,"chapter","第三章　雾中来信",v,"""山里的雾，是从后半夜起的。
沈砚推开窗时，院中的老槐树只剩下一道模糊的影子。檐下积了一夜的雨水，正一滴一滴落进青石板的凹处，敲出细碎的声响。
他低头看了一眼手里的信。
信封是寻常的牛皮纸，边角微微卷起，封口处压着一枚暗红的火漆。火漆上的纹路他再熟悉不过了——一只衔着松枝的白鹤。
那是父亲的私印。
可父亲已经死了十年。
“什么时候送来的？”他问。
阿青站在门边，怀里还抱着一捆沾了露水的柴。她想了想，说：“天还没亮。有人敲了三下门，等我出去，石阶上就只剩这封信了。”
沈砚用指腹轻轻摩挲着那枚火漆。十年前的那个雨夜，他亲手把这方印放进了父亲的棺木里。
远处忽然传来一声钟响。
他抬起头，隔着层层白雾望向北山。那里曾经有一座寺庙，后来山火烧了三天三夜，连寺门前的石狮子都裂成了两半。
第二声钟响的时候，他拆开了信。""")
        for title in ["第四章　北山古寺","第五章　夜行人","第六章　暗流"]:
            add(conn,"chapter",title,v)
        v = add(conn,"volume","第二卷　长河入梦",book)
        add(conn,"chapter","第七章　孤舟",v)
        add(conn,"note","沈砚",book,"离乡十年，随身带着父亲留下的旧罗盘。")
        add(conn,"note","白鹤印",book,"沈家私印，图案为白鹤衔松。")

libraries = {1: db}
library_lock = Lock()

def library(request: Request):
    return library_for(request.state.user["id"])

def library_for(uid):
    with library_lock:
        if uid not in libraries:
            engine = create_engine("sqlite:///" + str(root / f"data/library-{uid}.db"))
            event.listen(engine, "connect", setup)
            with engine.begin() as conn:
                meta.create_all(conn)
                if not high_water(conn,items):
                    book = add(conn, "book", "未命名作品")
                    add(conn, "chapter", "第一章", add(conn, "volume", "第一卷", book))
            libraries[uid] = engine
        return libraries[uid]

def get(conn, key):
    row = conn.execute(select(items).where(c.id==key, visible(items))).mappings().first()
    if not row:
        raise HTTPException(404)
    return row

@app.get("/api/tree")
def tree(db=Depends(library)):
    with db.connect() as conn:
        return [dict(r) for r in conn.execute(select(c.id,c.parent,c.kind,c.title,c.size)
            .where(visible(items)).order_by(c.id)).mappings()]

@app.get("/api/trash")
def trash(db=Depends(library)):
    with db.connect() as conn:
        books = [dict(r, kind="book") for r in conn.execute(
            select(c.id,c.title).where(c.kind=="trash").order_by(c.id.desc())).mappings()]
        volume, book = items.alias(), items.alias()
        query = (select(c.id,c.title,volume.c.title.label("volume"),book.c.title.label("book"))
            .select_from(items.join(volume,c.parent==volume.c.id).join(book,volume.c.parent==book.c.id))
            .where(c.kind=="trash_chapter",book.c.kind=="book").order_by(c.id.desc()))
        return books + [dict(r, kind="chapter") for r in conn.execute(query).mappings()]

@app.post("/api/chapters/{key}/{action}")
def manage_chapter(key: int, action: str, db=Depends(library)):
    if action not in ("trash","restore","purge"):
        raise HTTPException(404)
    with db.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        expected = "chapter" if action == "trash" else "trash_chapter"
        parent = conn.scalar(select(c.parent).where(c.id==key,c.kind==expected))
        if not parent or get(conn,parent)["kind"] != "volume":
            raise HTTPException(409, "章节状态已改变，请刷新目录")
        if action == "purge":
            remove_rows(conn, items, history, c.id==key)
        else:
            conn.execute(update(items).where(c.id==key).values(
                kind="trash_chapter" if action=="trash" else "chapter",version=c.version+1))
    return {"ok": True}

@app.post("/api/books/{key}/{action}")
def manage_book(key: int, action: str, db=Depends(library)):
    if action not in ("trash","restore","purge"):
        raise HTTPException(404)
    with db.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        expected = "book" if action == "trash" else "trash"
        if conn.scalar(select(c.kind).where(c.id==key, c.parent.is_(None))) != expected:
            raise HTTPException(409, "作品状态已改变，请刷新书架")
        if action == "purge":
            remove_rows(conn, items, history, c.id.in_(branch(items,c.id==key)))
        else:
            conn.execute(update(items).where(c.id==key).values(
                kind="trash" if action=="trash" else "book", version=c.version+1))
        unlist(conn, listings, grants, key)
    return {"ok": True}

@app.get("/api/item/{key}")
def read(key:int, db=Depends(library)):
    with db.connect() as conn:
        return dict(get(conn,key))

class New(BaseModel):
    title:str = Field(min_length=1,max_length=200)
    kind:str
    parent:int|None=None

@app.post("/api/item")
def create(data:New, db=Depends(library)):
    with db.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        if data.kind=="book":
            book=add(conn,"book",data.title)
            return add(conn,"chapter","第一章",add(conn,"volume","第一卷",book))
        if {"chapter":"volume","volume":"book","note":"book"}.get(data.kind)!=get(conn,data.parent)["kind"]:
            raise HTTPException(400)
        return add(conn,data.kind,data.title,data.parent)

class Change(BaseModel):
    title:str = Field(min_length=1,max_length=200)
    body:dict
    version:int

@app.put("/api/item/{key}")
def save(key:int,data:Change, db=Depends(library)):
    with db.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        old=get(conn,key)
        size=len("".join("".join(paragraphs(data.body)).split()))
        result=conn.execute(update(items).where(c.id==key,c.version==data.version)
            .values(title=data.title,body=data.body,size=size,version=c.version+1))
        if not result.rowcount:
            raise HTTPException(409)
        conn.execute(insert(history).values(item=key,title=old.title,body=old.body,
            time=datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        return data.version+1

@app.get("/api/history/{key}")
def versions(key:int, db=Depends(library)):
    with db.connect() as conn:
        get(conn,key)
        return [dict(r) for r in conn.execute(select(history).where(history.c.item==key)
            .order_by(history.c.id.desc()).limit(50)).mappings()]

def manuscript(conn, item, level=0):
    yield level, item["title"]
    if item["kind"] == "chapter":
        for paragraph in paragraphs(item["body"]):
            yield None, paragraph
        return
    child_kind = {"book": "volume", "volume": "chapter"}[item["kind"]]
    query = select(items).where(c.parent == item["id"], c.kind == child_kind).order_by(c.id)
    for child in conn.execute(query).mappings():
        yield from manuscript(conn, child, level + 1)

FORMATS = {"epub":"application/epub+zip", "txt":"text/plain", "md":"text/markdown",
           "docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}

def render(fmt, blocks):
    buf = BytesIO()
    if fmt == "epub":
        write_epub(buf, blocks)
    elif fmt == "docx":
        doc = Document()
        for level, text in blocks:
            if level is None:
                doc.add_paragraph(text)
            else:
                doc.add_heading(text, level)
        doc.save(buf)
    elif fmt == "md":
        lines = (text if level is None else "#" * (level + 1) + " " + text
                 for level, text in blocks)
        buf.write("\n\n".join(lines).encode())
    else:
        lines = (text for _, text in blocks)
        buf.write("\n\n".join(lines).replace("\n", "\r\n").encode("utf-8-sig"))
    return buf.getvalue()

def filename(title):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', title).strip(' .')[:70] or "书稿"

def attachment(content, title, fmt):
    name = quote(filename(title),safe="")+"."+fmt
    return Response(content,media_type=FORMATS.get(fmt,"application/zip"),
        headers={"Content-Disposition":"attachment; filename*=UTF-8''"+name})

@app.get("/api/export/{key}/{fmt}")
def export(key: int, fmt: str, db=Depends(library)):
    if fmt not in FORMATS:
        raise HTTPException(404)
    with db.connect() as conn:
        conn.exec_driver_sql("BEGIN")
        item = get(conn, key)
        if item["kind"] not in {"book", "volume", "chapter"}:
            raise HTTPException(404)
        return attachment(render(fmt, manuscript(conn,item)),item["title"],fmt)

class Selection(BaseModel):
    chapters: set[int] = Field(min_length=1)
    separate: bool = True

def collection(title, rows):
    yield 0, title
    previous = None
    for chapter in rows:
        if chapter.parent != previous:
            yield 1, chapter.volume
            previous = chapter.parent
        yield 2, chapter.title
        for line in paragraphs(chapter.body):
            yield None, line

@app.post("/api/export/{key}/{fmt}")
def export_selection(key: int, fmt: str, data: Selection, db=Depends(library)):
    if fmt not in FORMATS:
        raise HTTPException(404)
    with db.connect() as conn:
        conn.exec_driver_sql("BEGIN")
        book = get(conn, key)
        if book["kind"] != "book":
            raise HTTPException(400, "请选择作品")
        volume = items.alias()
        query = (select(items,volume.c.title.label("volume"))
                 .select_from(items.join(volume,c.parent==volume.c.id))
                 .where(volume.c.kind=="volume",volume.c.parent==key,
                        c.kind=="chapter",c.id.in_(data.chapters))
                 .order_by(volume.c.id,c.id))
        rows = conn.execute(query).all()
        if len(rows) != len(data.chapters):
            raise HTTPException(409, "章节目录已变化，请刷新后重新选择")
        if len(rows)==1:
            return attachment(render(fmt,manuscript(conn,rows[0]._mapping)),rows[0].title,fmt)
        title = book["title"]+"（选章）"
        if not data.separate:
            return attachment(render(fmt,collection(title,rows)),title,fmt)
        buf = BytesIO()
        with ZipFile(buf,"w",ZIP_DEFLATED) as archive:
            for index, chapter in enumerate(rows,1):
                path = f"{index:04d} {filename(chapter.title)}.{fmt}"
                archive.writestr(path,render(fmt,manuscript(conn,chapter._mapping)))
        return attachment(buf.getvalue(),title,"zip")

install_drive(app, db, library_for, items, history, paragraphs)
install_reading(app, db, library_for, lambda uid: uid == 1 or (root / f"data/library-{uid}.db").is_file(),
                items, listings, grants, paragraphs)

@app.get("/write")
@app.get("/read")
def workspace_page():
    return FileResponse(root / "frontend/dist/index.html")

app.mount("/",StaticFiles(directory=root/"frontend/dist",html=True))
