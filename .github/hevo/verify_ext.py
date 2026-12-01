"""Verify a Hevo iceberg extension build the way the loader image uses it.

1. Stock duckdb 2.0.0 installs httpfs, avro, iceberg into a fresh extension directory.
2. FORCE INSTALL '<file>' with allow_unsigned_extensions (what DuckDbExtensionInstaller does).
3. A new process-level database with autoinstall/autoload off loads all three from the directory;
   the iceberg build must report EXPECTED_VERSION from the file it was installed from.
4. A CDC MERGE (UPDATE + INSERT) and an INSERT-only MERGE against a local Iceberg REST catalog give
   the expected rows.
"""
import os
import sys
import tempfile

import duckdb

FILE = sys.argv[1]
ENDPOINT = sys.argv[2]
EXPECTED_VERSION = "4c0c0874c4-mergepar"
extdir = tempfile.mkdtemp(prefix="extdir-")

stock = duckdb.connect()
stock.execute(f"SET extension_directory = '{extdir}'")
for e in ("httpfs", "avro", "iceberg"):
    stock.execute(f"INSTALL {e}")
stock.close()

inst = duckdb.connect(config={"allow_unsigned_extensions": "true"})
inst.execute(f"SET extension_directory = '{extdir}'")
inst.execute(f"FORCE INSTALL '{FILE}'")
inst.close()

con = duckdb.connect(config={"allow_unsigned_extensions": "true"})
con.execute("SET autoinstall_known_extensions = false")
con.execute("SET autoload_known_extensions = false")
con.execute(f"SET extension_directory = '{extdir}'")
for e in ("httpfs", "avro", "iceberg"):
    con.execute(f"LOAD {e}")
rows = con.execute(
    "SELECT extension_name, extension_version, install_mode, installed_from FROM duckdb_extensions()"
    " WHERE loaded AND extension_name IN ('httpfs', 'avro', 'iceberg') ORDER BY 1"
).fetchall()
for r in rows:
    print("EXTENSION", r)
iceberg = [r for r in rows if r[0] == "iceberg"][0]
assert iceberg[1] == EXPECTED_VERSION, iceberg
assert iceberg[2] == "CUSTOM_PATH", iceberg
print("PLATFORM", con.execute("PRAGMA platform").fetchone()[0], "DUCKDB", duckdb.__version__)

con.execute(f"ATTACH '' AS ice (TYPE iceberg, ENDPOINT '{ENDPOINT}', AUTHORIZATION_TYPE 'none')")
con.execute("CREATE SCHEMA IF NOT EXISTS ice.db")
con.execute("CREATE TABLE ice.db.t (id BIGINT, name VARCHAR)")
con.execute("INSERT INTO ice.db.t SELECT i, 'old' FROM range(1000) r(i)")
# CDC MERGE: 500 updates (ids 500-999) and 1,000 inserts (ids 1000-1999) in one statement.
con.execute(
    "MERGE INTO ice.db.t AS T USING (SELECT i AS id, 'new' AS name FROM range(500, 2000) r(i)) AS S"
    " ON T.id = S.id WHEN MATCHED THEN UPDATE SET name = S.name"
    " WHEN NOT MATCHED THEN INSERT VALUES (S.id, S.name)"
)
got = con.execute(
    "SELECT count(*), count(DISTINCT id), sum(CASE WHEN name = 'new' THEN 1 ELSE 0 END) FROM ice.db.t"
).fetchone()
print("CDC MERGE rows, distinct ids, new:", got)
assert got == (2000, 2000, 1500), got
con.execute("CREATE TABLE ice.db.e (id BIGINT, name VARCHAR)")
con.execute(
    "MERGE INTO ice.db.e AS T USING (SELECT i AS id, 'x' AS name FROM range(100000) r(i)) AS S"
    " ON T.id = S.id WHEN MATCHED THEN UPDATE SET name = S.name"
    " WHEN NOT MATCHED THEN INSERT VALUES (S.id, S.name)"
)
got = con.execute("SELECT count(*), count(DISTINCT id) FROM ice.db.e").fetchone()
print("Empty-table CDC MERGE rows:", got)
assert got == (100000, 100000), got
print("VERIFY_OK")
