"""Read ClearWriter archives without extracting files into the filesystem."""
from datetime import datetime
from hashlib import sha256
import json
from secrets import token_urlsafe
from tempfile import SpooledTemporaryFile
from zipfile import ZipFile, BadZipFile

from fastapi import HTTPException, Request
from google.auth.exceptions import RefreshError
from sqlalchemy import select, insert, update
from .shelf import high_water, visible, remove_rows

LIMIT = 512 * 1024 * 1024
leases = {}

def require(ok):
    if not ok:
        raise ValueError("invalid snapshot")

def entries(z, name):
    with z.open(name + ".jsonl") as src:
        while line := src.readline(16 * 1024 * 1024 + 1):
            require(len(line) <= 16 * 1024 * 1024)
            row = json.loads(line)
            require(type(row["id"]) is int and row["id"] > 0)
            require(isinstance(row["title"], str) and 0 < len(row["title"]) <= 200)
            body = row["body"]
            require(body["type"] == "doc" and isinstance(body["content"], list) and body["content"])
            for p in body["content"]:
                require(p["type"] == "paragraph" and isinstance(p.get("content", []), list))
                for t in p.get("content", []):
                    require(t["type"] == "hardBreak" or
                            (t["type"] == "text" and isinstance(t["text"],str) and t["text"]))
                    for mark in t.get("marks", []):
                        require(mark["type"] in ("bold","italic","underline","strike"))
            yield row

def inspect(z):
    names = z.namelist()
    require(all(names.count(n) == 1 for n in ("items.jsonl","history.jsonl")))
    require(sum(z.getinfo(n).file_size for n in ("items.jsonl","history.jsonl")) <= LIMIT)
    kinds, books, with_volumes = {}, {}, set()
    counts = dict(book=0, volume=0, chapter=0, note=0, history=0)
    expected = {"volume":"book","note":"book","chapter":"volume"}
    for row in entries(z, "items"):
        key, parent, kind = row["id"], row["parent"], row["kind"]
        require(key not in kinds and type(row["version"]) is int and row["version"] > 0)
        if kind == "book":
            require(parent is None)
            books[key] = row["title"]
        else:
            require(type(parent) is int and kinds.get(parent) == expected[kind])
            if kind == "volume":
                with_volumes.add(parent)
        kinds[key] = kind
        counts[kind] += 1
    require(books and with_volumes == set(books))
    last = 0
    for row in entries(z, "history"):
        require(row["id"] > last and row["item"] in kinds and isinstance(row["time"], str))
        last = row["id"]
        counts["history"] += 1
    return {**counts, "titles":list(books.values())}

def import_rows(conn, z, items, history, paragraphs, replace):
    # New IDs prevent pre-restore browser drafts and stale tabs from targeting restored chapters.
    base = high_water(conn, items)
    if replace:
        # Preserve the original parent tree for chapters already in the recycle bin.
        c = items.c
        volumes = select(c.parent).where(c.kind=="trash_chapter")
        roots = select(c.parent).where(c.kind=="volume", c.id.in_(volumes))
        conn.execute(update(items).where(c.kind=="book", c.id.in_(roots))
                     .values(kind="trash", version=c.version+1))
        remove_rows(conn, items, history, visible(items))
    ids = {None:None}
    for row in entries(z, "items"):
        title = row["title"]
        if not replace and row["kind"] == "book":
            title = title[:194] + "（云端副本）"
        body = row["body"]
        key = base + len(ids)
        conn.execute(insert(items).values(id=key, parent=ids[row["parent"]], kind=row["kind"],
            title=title, body=body, version=1, size=len("".join("".join(paragraphs(body)).split()))))
        ids[row["id"]] = key
    for row in entries(z, "history"):
        conn.execute(insert(history).values(item=ids[row["item"]], title=row["title"],
            body=row["body"], time=row["time"]))

def files(session, drive, uid, row):
    params = {"q":f"name = 'ClearWriter-{uid}.zip' and trashed = false",
              "orderBy":"modifiedTime desc","fields":"nextPageToken,files(id,name,modifiedTime,size)"}
    choices = {}
    while True:
        res = session.get(drive + "/files", params=params, timeout=30)
        res.raise_for_status()
        page = res.json()
        for f in page["files"]:
            choices[f["id"]] = f
        if not page.get("nextPageToken"):
            break
        params["pageToken"] = page["nextPageToken"]
    if row.file and row.file not in choices:
        res = session.get(drive + "/files/" + row.file, params={"fields":"id,name,modifiedTime,size,trashed"}, timeout=30)
        if res.status_code != 404:
            res.raise_for_status()
            f = res.json()
            if not f["trashed"]:
                choices[f["id"]] = f
    return choices

def download(session, drive, file, stream):
    require(0 < int(file["size"]) <= LIMIT)
    checksum = sha256()
    with session.get(drive + "/files/" + file["id"], params={"alt":"media"}, stream=True, timeout=90) as res:
        res.raise_for_status()
        for chunk in res.iter_content(256*1024):
            require(stream.tell()+len(chunk) <= LIMIT)
            stream.write(chunk)
            checksum.update(chunk)
    require(stream.tell() == int(file["size"]))
    stream.seek(0)
    return checksum.digest()

def install_restore(app, drive, data, get, session_for, mutex, now, library_for, items, history, paragraphs, archive):
    @app.post("/api/drive/restore")
    def restore(request: Request, payload: dict):
        uid = request.state.user["id"]
        action = payload.get("action")
        with mutex(uid):
            row = get(uid)
            if not row:
                raise HTTPException(409, "请先绑定 Google Drive")
            lease = leases.get(uid)
            if action == "cancel":
                if lease and lease["token"] == payload.get("token"):
                    leases.pop(uid)
                return {"ok":True}
            if action not in ("list","preview","copy","replace"):
                raise HTTPException(400, "请选择恢复方式")
            if action != "list" and (not lease or lease["token"] != payload.get("token")
                or lease["expires"] <= now() or lease["session"] != request.cookies["cw_account"]):
                raise HTTPException(409, "预览已过期，请重新选择备份")
            engine = library_for(uid)
            try:
                with session_for(row) as session, SpooledTemporaryFile(max_size=8*1024*1024) as stream:
                    if action == "list":
                        choices = files(session, drive, uid, row)
                        if not choices:
                            raise HTTPException(404, "当前 Google 账号中没有找到可用的书架备份")
                        lease = leases[uid] = dict(token=token_urlsafe(24), expires=now()+600,
                            choices=choices, session=request.cookies["cw_account"])
                        return {"token":lease["token"], "files":list(choices.values())}
                    file = lease["choices"].get(payload.get("file"))
                    if not file:
                        raise HTTPException(400, "请选择列表中的备份")
                    digest = download(session, drive, file, stream)
                    with ZipFile(stream) as z:
                        summary = inspect(z)
                        with engine.begin() as conn:
                            conn.exec_driver_sql("BEGIN" if action == "preview" else "BEGIN IMMEDIATE")
                            stamp = conn.execute(select(items.c.id, items.c.version).order_by(items.c.id)).all()
                            if action == "preview":
                                lease.update(stamp=stamp, digest=digest, file=file["id"], expires=now()+600)
                                return summary
                            if (lease.get("file") != file["id"] or lease.get("digest") != digest
                                or lease.get("stamp") != stamp or lease["expires"] <= now()):
                                raise HTTPException(409, "云端或服务器书稿有变化，请重新预览")
                            backup = data / f"before-restore-{uid}-{datetime.now():%Y%m%d-%H%M%S-%f}.zip"
                            with backup.open("xb") as output:
                                archive(conn, output, items, history, paragraphs)
                            import_rows(conn, z, items, history, paragraphs, action == "replace")
                leases.pop(uid, None)
                return {"backup":backup.name}
            except HTTPException:
                raise
            except RefreshError:
                raise HTTPException(400, "授权已过期，请重新绑定 Google Drive")
            except (BadZipFile, ValueError, KeyError, TypeError, RecursionError):
                raise HTTPException(400, "备份格式不完整、文件过大或内容已变化，请重新选择")
            except Exception:
                raise HTTPException(502, "恢复失败，请检查云端连接及服务器磁盘空间")
