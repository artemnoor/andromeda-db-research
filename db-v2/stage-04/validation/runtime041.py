"""Deploy guarded Stage 04.1 API into the disposable Stage 04 PostgreSQL lab."""
import secrets

import psycopg
from psycopg import sql

from lab import HERE, deploy

ACTIONS={"importer":"ingest","editor":"edit","reviewer":"review","publisher":"publish","reader":"read",
         "projector":"project"}
GROUPS={"importer":"import","editor":"editor","reviewer":"review","publisher":"publish","reader":"reader",
        "projector":"project"}


def deploy_runtime(conn):
    deploy(conn)
    for script in sorted((HERE/"experimental-schema/runtime").glob("*.sql")):
        source=script.read_text(encoding="utf-8")
        try:
            conn.execute(source)
        except psycopg.Error as error:
            offset=int(error.diag.statement_position or 1)-1
            line=source.count("\n",0,offset)+1
            raise RuntimeError(f"{script.name}:{line}: {error.diag.message_primary}") from None
    conn.commit()


class Sessions:
    def __init__(self, cluster, admin, organizations):
        self.cluster=cluster
        self.credentials={}
        for org in organizations:
            admin.execute("INSERT INTO r041.organization VALUES (%s)",(org,))
        for name,action in ACTIONS.items():
            self.grant_actor(admin,name,GROUPS[name],action,organizations[0])
        admin.commit()

    def grant_actor(self,admin,name,group,action,organization):
        actor=f"test041_{name}"
        password=secrets.token_urlsafe(24)
        admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(actor),sql.Literal(password)))
        admin.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(f"s041_{group}"),sql.Identifier(actor)))
        admin.execute("INSERT INTO r041.access(actor,organization,capability) VALUES (%s,%s,%s)",(actor,organization,action))
        self.credentials[name]=(actor,password)

    def connect(self,name,*,autocommit=False):
        user,password=self.credentials[name]
        return psycopg.connect(host="127.0.0.1",port=self.cluster.port,dbname="postgres",user=user,password=password,
                               connect_timeout=5,options="-c statement_timeout=15000 -c lock_timeout=8000",
                               autocommit=autocommit)
