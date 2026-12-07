"""add folders: each owner's folders of decks, which can sit inside each other

- `folders` belongs to a user (`owner_id`) or an owner key (`owner_hash`), like
  a deck. `parent_id` points at the folder it sits in. Each owner has one
  top-level folder, "Main"; every other folder is inside it (or deeper).
- `decks.folder_id` puts every deck in exactly one folder. Deleting a folder
  deletes the folders and decks inside it.
- Each owner that already has decks gets a top-level "Main" folder, and all
  their decks move into it.
- A deck's owner is now its folder's owner, so `decks.owner_id` and
  `decks.owner_hash` are dropped.

Revision ID: 0005_folders
Revises: 0004_card_names
Create Date: 2026-12-07

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_folders"
down_revision: Union[str, None] = "0004_card_names"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "folders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("owner_hash", sa.String(length=64), nullable=True),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("owner_id IS NOT NULL OR owner_hash IS NOT NULL", name="folders_have_an_owner"),
        sa.CheckConstraint("parent_id IS NULL OR parent_id <> id", name="folders_not_inside_themselves"),
        sa.CheckConstraint("parent_id IS NOT NULL OR name = 'Main'", name="folders_only_main_at_top"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_id"], ["folders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "owner_id", "owner_hash", "parent_id", "name",
            name="uq_folders_owner_parent_name", postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index("ix_folders_owner_id", "folders", ["owner_id"])
    op.create_index("ix_folders_owner_hash", "folders", ["owner_hash"])
    op.create_index("ix_folders_parent_id", "folders", ["parent_id"])

    op.add_column("decks", sa.Column("folder_id", sa.Uuid(), nullable=True))
    # A Main folder for every owner that has decks, then move their decks into it.
    op.execute(
        """
        INSERT INTO folders (id, owner_id, owner_hash, name)
        SELECT gen_random_uuid(), owner_id, owner_hash, 'Main'
        FROM (SELECT DISTINCT owner_id, owner_hash FROM decks) AS owners
        """
    )
    op.execute(
        """
        UPDATE decks d SET folder_id = f.id
        FROM folders f
        WHERE f.parent_id IS NULL AND f.name = 'Main'
          AND f.owner_id IS NOT DISTINCT FROM d.owner_id
          AND f.owner_hash IS NOT DISTINCT FROM d.owner_hash
        """
    )
    op.alter_column("decks", "folder_id", nullable=False)
    op.create_foreign_key("decks_folder_id_fkey", "decks", "folders", ["folder_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_decks_folder_id", "decks", ["folder_id"])

    # The folder now says who owns a deck.
    op.drop_constraint("decks_have_an_owner", "decks", type_="check")
    op.drop_column("decks", "owner_id")  # also drops its index and foreign key
    op.drop_column("decks", "owner_hash")


def downgrade() -> None:
    # Give decks their owner columns back, copied from their folders.
    op.add_column("decks", sa.Column("owner_id", sa.Uuid(), nullable=True))
    op.add_column("decks", sa.Column("owner_hash", sa.String(length=64), nullable=True))
    op.execute("UPDATE decks d SET owner_id = f.owner_id, owner_hash = f.owner_hash FROM folders f WHERE f.id = d.folder_id")
    op.create_foreign_key("decks_owner_id_fkey", "decks", "users", ["owner_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_decks_owner_id", "decks", ["owner_id"])
    op.create_index("ix_decks_owner_hash", "decks", ["owner_hash"])
    op.create_check_constraint("decks_have_an_owner", "decks", "owner_id IS NOT NULL OR owner_hash IS NOT NULL")

    op.drop_index("ix_decks_folder_id", table_name="decks")
    op.drop_constraint("decks_folder_id_fkey", "decks", type_="foreignkey")
    op.drop_column("decks", "folder_id")
    op.drop_table("folders")
