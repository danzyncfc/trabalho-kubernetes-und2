from contextlib import closing

import psycopg2

from .entities import Repository


class PostgresRepository(Repository):
    def __init__(self, db_string):
        self.db_string = db_string
        with closing(self.connect()) as conn, conn, conn.cursor() as cursor:
            # Serialize schema creation across replicas starting together.
            cursor.execute("SELECT pg_advisory_xact_lock(1457602)")
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS game (
                    game_id TEXT PRIMARY KEY,
                    password TEXT,
                    attempts INTEGER
                )
            """)

    def connect(self):
        return psycopg2.connect(self.db_string, connect_timeout=3)

    def check(self):
        with closing(self.connect()) as conn, conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM game LIMIT 1")

    def store(self, game_id, data):
        with closing(self.connect()) as conn, conn, conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO game (game_id, password, attempts) VALUES (%s, %s, 0)",
                (game_id, data["password"]),
            )

    def retrieve(self, game_id):
        with closing(self.connect()) as conn, conn.cursor() as cursor:
            cursor.execute(
                "SELECT password, attempts FROM game WHERE game_id = %s", (game_id,)
            )
            row = cursor.fetchone()
        if row is None:
            raise KeyError(game_id)
        return {"password": row[0], "attempts": row[1]}
