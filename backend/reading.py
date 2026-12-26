"""Each author's library owns its listings and reading permissions."""
from fastapi import HTTPException, Request
from sqlalchemy import Column, Integer, String, Table, func, select

from .accounts import users


def reading_tables(meta):
    listings = Table("reading_listings", meta, Column("book", Integer, primary_key=True))
    grants = Table("reading_grants", meta,
                   Column("book", Integer, primary_key=True),
                   Column("reader", Integer, primary_key=True),
                   Column("status", String, nullable=False))
    return listings, grants


def unlist(conn, listings, grants, book):
    conn.execute(grants.delete().where(grants.c.book == book))
    conn.execute(listings.delete().where(listings.c.book == book))


def install_reading(app, db, library_for, exists, items, listings, grants, paragraphs):
    c, g = items.c, grants.c
    books = select(c.id, c.title).where(c.kind == "book", c.parent.is_(None))
    listed = books.join(listings, listings.c.book == c.id)

    def library(owner):
        if not exists(owner):
            raise HTTPException(404, "作品未开放申请")
        with db.connect() as conn:
            if not conn.scalar(select(users.c.id).where(users.c.id == owner)):
                raise HTTPException(404, "作品未开放申请")
        return library_for(owner)

    @app.get("/api/reading/pending")
    def pending(request: Request):
        uid = request.state.user["id"]
        if not exists(uid):
            return 0
        with library_for(uid).connect() as conn:
            return conn.scalar(select(func.count()).select_from(grants).where(
                g.status == "pending", g.book.in_(listed.with_only_columns(c.id))))

    @app.get("/api/reading")
    def catalog(request: Request):
        uid = request.state.user["id"]
        with db.connect() as conn:
            names = dict(conn.execute(select(users.c.id, users.c.name)).all())
        mine, others, incoming = [], [], []
        with library_for(uid).connect() as conn:
            for key, title, shared in conn.execute(books.outerjoin(
                    listings, listings.c.book == c.id).add_columns(listings.c.book).order_by(c.id)):
                mine.append(dict(id=key, title=title, listed=shared is not None))
            for key, title, reader, status in conn.execute(listed.join(
                    grants, g.book == c.id).add_columns(g.reader, g.status)
                    .where(g.status.in_(("pending", "approved")))):
                if reader in names:
                    incoming.append(dict(id=key, title=title, reader=reader, name=names[reader], status=status))
        for owner, name in names.items():
            if owner == uid or not exists(owner):
                continue
            with library_for(owner).connect() as conn:
                for key, title, status in conn.execute(listed.outerjoin(
                        grants, (g.book == c.id) & (g.reader == uid)).add_columns(g.status)):
                    others.append(dict(owner=owner, name=name, id=key, title=title, status=status))
        return dict(mine=mine, others=others, incoming=incoming)

    @app.post("/api/reading/listing/{book}/{action}")
    def listing(book: int, action: str, request: Request):
        with library_for(request.state.user["id"]).begin() as conn:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            if not conn.scalar(books.where(c.id == book)):
                raise HTTPException(404, "作品不存在")
            if action == "open":
                conn.execute(listings.insert().prefix_with("OR IGNORE").values(book=book))
            elif action == "close":
                unlist(conn, listings, grants, book)
            else:
                raise HTTPException(404)
        return {"ok": True}

    @app.post("/api/reading/request/{owner}/{book}")
    def apply(owner: int, book: int, request: Request):
        reader = request.state.user["id"]
        if reader == owner:
            raise HTTPException(400, "不能申请自己的作品")
        with library(owner).begin() as conn:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            if not conn.scalar(listed.where(c.id == book)):
                raise HTTPException(404, "作品未开放申请")
            condition = (g.book == book) & (g.reader == reader)
            status = conn.scalar(select(g.status).where(condition))
            if status in ("pending", "approved"):
                raise HTTPException(409, "申请状态已变化，请刷新")
            if status:
                conn.execute(grants.update().where(condition).values(status="pending"))
            else:
                conn.execute(grants.insert().values(book=book, reader=reader, status="pending"))
        return {"ok": True}

    @app.post("/api/reading/decision/{book}/{reader}/{action}")
    def decide(book: int, reader: int, action: str, request: Request):
        changes = {"approve": ("pending", "approved"), "reject": ("pending", "rejected"),
                   "revoke": ("approved", "revoked")}
        if action not in changes:
            raise HTTPException(404)
        current, target = changes[action]
        with library_for(request.state.user["id"]).begin() as conn:
            result = conn.execute(grants.update().where(g.book == book, g.reader == reader,
                g.status == current, g.book.in_(listed.with_only_columns(c.id))).values(status=target))
            if not result.rowcount:
                raise HTTPException(409, "申请状态已变化，请刷新")
        return {"ok": True}

    @app.get("/api/reading/book/{owner}/{book}")
    def preview(owner: int, book: int, request: Request, chapter: int | None = None):
        with library(owner).connect() as conn:
            conn.exec_driver_sql("BEGIN")
            title = conn.scalar(listed.with_only_columns(c.title).join(grants, g.book == c.id)
                .where(c.id == book, g.reader == request.state.user["id"], g.status == "approved"))
            if title is None:
                raise HTTPException(403, "暂无阅读权限，请返回书库查看申请状态")
            volumes = items.alias("volumes")
            chapters = select(c.id, c.title, volumes.c.title.label("volume")).select_from(
                items.join(volumes, c.parent == volumes.c.id)).where(
                volumes.c.parent == book, volumes.c.kind == "volume", c.kind == "chapter")
            if chapter is not None:
                body = conn.scalar(chapters.with_only_columns(c.body).where(c.id == chapter))
                if body is None:
                    raise HTTPException(404, "章节不存在，请重新打开作品")
                return {"paragraphs": list(paragraphs(body))}
            rows = conn.execute(chapters.order_by(volumes.c.id, c.id)).mappings()
            return {"title": title, "chapters": [dict(row) for row in rows]}
