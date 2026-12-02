import sqlite3


def test_legacy_memory_table_gets_access_columns(tmp_path, monkeypatch):
    import agents.memory_agent as memory_module

    database = tmp_path / "legacy.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            "CREATE TABLE memories (id INTEGER PRIMARY KEY, key TEXT NOT NULL, "
            "value TEXT NOT NULL, topic TEXT DEFAULT 'general', "
            "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, "
            "last_accessed TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO memories (key, value) VALUES ('name', 'Monday user')"
        )
    monkeypatch.setattr(memory_module, "MEMORIES_DB_PATH", database)
    agent = memory_module.MemoryAgent()
    columns = {row[1] for row in sqlite3.connect(database).execute("PRAGMA table_info(memories)")}
    assert "access_count" in columns
    assert agent.recall("name")["success"] is True