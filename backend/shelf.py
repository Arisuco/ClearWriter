from sqlalchemy import Column, Integer, Table, select, func, delete

def shelf_state(meta):
    return Table("shelf_state", meta, Column("id", Integer, primary_key=True),
                 Column("last_id", Integer, nullable=False))

def high_water(conn, items):
    state = items.metadata.tables["shelf_state"]
    return max(conn.scalar(select(func.max(items.c.id))) or 0,
               conn.scalar(select(state.c.last_id).where(state.c.id == 1)) or 0)

def branch(items, root):
    c = items.c
    descendants = select(c.id).where(root).cte(recursive=True)
    descendants = descendants.union_all(select(c.id).join(descendants, c.parent == descendants.c.id))
    return select(descendants.c.id)

def visible(items):
    return items.c.id.not_in(branch(items, items.c.kind.in_(("trash", "trash_chapter"))))

def remove_rows(conn, items, history, condition):
    # Keep IDs unique even after the highest numbered chapter is purged.
    state = items.metadata.tables["shelf_state"]
    top = high_water(conn, items)
    conn.execute(state.insert().prefix_with("OR REPLACE").values(id=1, last_id=top))
    conn.execute(delete(history).where(history.c.item.in_(select(items.c.id).where(condition))))
    conn.execute(delete(items).where(condition))
