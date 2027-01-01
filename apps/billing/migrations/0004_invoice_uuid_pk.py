import uuid

from django.db import migrations, models


def convert_invoice_pk_to_uuid(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return

    with schema_editor.connection.cursor() as cur:
        # 1. Inspect existing FK & unique constraints targeting billing_invoice
        cur.execute("""
            SELECT tc.table_name, kcu.column_name, tc.constraint_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
            JOIN information_schema.constraint_column_usage ccu
              ON ccu.constraint_name = tc.constraint_name AND ccu.table_schema = tc.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY'
              AND ccu.table_name = 'billing_invoice'
              AND ccu.column_name = 'id';
        """)
        fk_rows = cur.fetchall()

        # 2. Add UUID column to billing_invoice & backfill with gen_random_uuid()
        cur.execute("ALTER TABLE billing_invoice ADD COLUMN uuid_id uuid;")
        cur.execute("UPDATE billing_invoice SET uuid_id = gen_random_uuid() WHERE uuid_id IS NULL;")
        cur.execute("ALTER TABLE billing_invoice ALTER COLUMN uuid_id SET NOT NULL;")

        # 3. For every referencing table, add a matching uuid column & backfill via JOIN
        for table, col, fk_name in fk_rows:
            tmp_col = f"{col}_uuid"
            cur.execute(f'ALTER TABLE "{table}" ADD COLUMN "{tmp_col}" uuid;')
            cur.execute(
                f'UPDATE "{table}" t SET "{tmp_col}" = i.uuid_id '
                f'FROM billing_invoice i WHERE t."{col}" = i.id;'
            )
            cur.execute(f'ALTER TABLE "{table}" DROP CONSTRAINT "{fk_name}";')

        # 4. Drop unique constraint that references parent_recurring_schedule_id? (no, only invoice.id)
        # Drop old PK on billing_invoice
        cur.execute("""
            SELECT constraint_name FROM information_schema.table_constraints
            WHERE table_name = 'billing_invoice' AND constraint_type = 'PRIMARY KEY';
        """)
        pk_name = cur.fetchone()[0]
        cur.execute(f'ALTER TABLE billing_invoice DROP CONSTRAINT "{pk_name}";')
        cur.execute("ALTER TABLE billing_invoice DROP COLUMN id;")
        cur.execute("ALTER TABLE billing_invoice RENAME COLUMN uuid_id TO id;")
        cur.execute("ALTER TABLE billing_invoice ADD PRIMARY KEY (id);")

        # 5. Swap each referencing column to uuid and recreate FK (+ unique for OneToOne tables)
        one_to_one_tables = {"billing_recurringinvoiceschedule", "checklist_checklistitem"}
        for table, col, fk_name in fk_rows:
            tmp_col = f"{col}_uuid"
            cur.execute(f'ALTER TABLE "{table}" DROP COLUMN "{col}";')
            cur.execute(f'ALTER TABLE "{table}" RENAME COLUMN "{tmp_col}" TO "{col}";')
            if table == "billing_recurringinvoiceschedule":
                cur.execute(f'ALTER TABLE "{table}" ALTER COLUMN "{col}" SET NOT NULL;')
                cur.execute(f'ALTER TABLE "{table}" ADD CONSTRAINT "{table}_{col}_key" UNIQUE ("{col}");')
            elif table == "checklist_checklistitem":
                cur.execute(f'ALTER TABLE "{table}" ADD CONSTRAINT "{table}_{col}_key" UNIQUE ("{col}");')
            else:
                cur.execute(f'ALTER TABLE "{table}" ALTER COLUMN "{col}" SET NOT NULL;')
            cur.execute(
                f'ALTER TABLE "{table}" ADD CONSTRAINT "{fk_name}" '
                f'FOREIGN KEY ("{col}") REFERENCES billing_invoice(id) DEFERRABLE INITIALLY DEFERRED;'
            )
            cur.execute(f'CREATE INDEX IF NOT EXISTS "idx_{table}_{col}" ON "{table}" ("{col}");')


def bump_invoice_sequence(apps, schema_editor):
    Invoice = apps.get_model("billing", "Invoice")
    DocumentSequence = apps.get_model("core", "DocumentSequence")
    nums = [int(n) for n in Invoice.objects.values_list("number", flat=True) if n and n.isdigit()]
    max_num = max(nums, default=0)
    if max_num > 0:
        seq, _ = DocumentSequence.objects.get_or_create(
            doc_type="INV",
            financial_year="2026-27",
            defaults={"last_number": max_num},
        )
        if seq.last_number < max_num:
            seq.last_number = max_num
            seq.save(update_fields=["last_number"])


class Migration(migrations.Migration):
    dependencies = [
        ("billing", "0003_alter_invoiceitem_description_and_more"),
        ("checklist", "0001_initial"),
        ("core", "0006_companysettings_signatory_name_and_more"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(convert_invoice_pk_to_uuid, migrations.RunPython.noop),
                migrations.RunPython(bump_invoice_sequence, migrations.RunPython.noop),
            ],
            state_operations=[
                migrations.AlterField(
                    model_name="invoice",
                    name="id",
                    field=models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
            ],
        ),
    ]
