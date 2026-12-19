"""One dedicated connection per role for the two independent AC-09 consumers."""

from contextlib import contextmanager
from functools import partial

from andromeda_db2.adapters.bmstu import import_academic_slice


@contextmanager
def bmstu_attempt(db, roles, org, key):
    with (
        db.connect("importer", autocommit=True) as importer,
        db.connect("editor", autocommit=True) as editor,
        db.connect("reviewer", autocommit=True) as reviewer,
        db.admin(autocommit=True) as observer,
    ):
        run = partial(
            import_academic_slice,
            product_root=None,
            importer_conn=importer,
            importer_token=roles["importer"]["token"],
            editor_conn=editor,
            editor_token=roles["editor"]["token"],
            reviewer_conn=reviewer,
            reviewer_token=roles["reviewer"]["token"],
            org_id=org,
            run_key=key,
        )
        yield run, observer
