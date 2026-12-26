"""The normal API plus one address that uses up all memory. Used only by the memory test."""

from app import app

hoard = []


@app.post("/api/test/fill-memory")
def fill_memory():
    while True:
        hoard.append(b"x" * 10_000_000)
